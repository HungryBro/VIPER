#!/usr/bin/env python3
"""Spike (T0, Lab ของบท): รัน workflow ทั้งกราฟบน server ด้วย handler เดิมของ router

เป็นสคริปต์ทดลอง ไม่ได้เป็นส่วนของ server: เรียก handler เป็นฟังก์ชัน Python ตรง ๆ (ไม่ยิง HTTP)
ใช้ SQLite ในหน่วยความจำ และเขียนไฟล์ผลลงโฟลเดอร์ใหม่ใต้ outputs/lesson-lab/spike/ เท่านั้น

ใช้: .venv/bin/python scripts/spike_server_runner.py
"""
import json
import os
import shutil
import sys
import tempfile
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPIKE_DIR = ROOT / "outputs" / "lesson-lab" / "spike"
SPIKE_DIR.mkdir(parents=True, exist_ok=True)
RUN_DIR = Path(tempfile.mkdtemp(prefix="run-", dir=SPIKE_DIR))

# ต้องตั้งก่อน import server: OUT และ engine ถูกอ่านตอน import และ .env ไม่ทับค่าที่ตั้งไว้แล้ว
os.environ["N2N_OUT"] = str(RUN_DIR)
os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, str(ROOT))
# ภาพตัวอย่างต้องอยู่ใต้ OUT จริง ๆ (symlink ออกนอก OUT ถูก resolve_image_path ปฏิเสธ)
shutil.copytree(ROOT / "outputs" / "samples", RUN_DIR / "samples")

from sqlalchemy import create_engine, func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from server import models  # noqa: E402
from server.routers import alignment, detection, features, matching  # noqa: E402
from server.utils_io import OUT, resolve_image_path  # noqa: E402

assert Path(OUT) == RUN_DIR, "N2N_OUT ไม่มีผล"
TEMPLATES = ("Homography Estimation", "Shapes — Detection & XAI")
FEATURE_ROUTES = {route.path.lstrip("/"): route.endpoint for route in features.router.routes}


def parents(node_id, nodes, edges):
    return [(edge, nodes[edge["source"]]) for edge in edges if edge["target"] == node_id]


def input_image(node_id, nodes, edges, results):
    """findInputImage (runners/utils.tsx): result.image ของ parent ตัวแรกที่มีค่า"""
    for _, parent in parents(node_id, nodes, edges):
        image = results[parent["id"]].get("image")
        if image:
            return image
    raise ValueError(f"{node_id}: no input image")


def given(**values):
    """JSON.stringify ของหน้าเว็บตัด key ที่เป็น undefined ออก ค่า default ของ request model จึงทำงาน"""
    return {key: value for key, value in values.items() if value is not None}


def csv_ints(value):
    return [int(item) for item in str(value or "").split(",") if item.strip()] or None


def run_node(node, nodes, edges, results, db):
    """คืน (result ที่ส่งให้โหนดถัดไป, ค่าตัวเลขหลัก, ภาพผลลัพธ์)"""
    kind, node_id = node["type"], node["id"]
    payload = node.get("data", {}).get("payload") or {}
    params = dict(payload.get("params") or {})

    if kind == "image-input":
        url = payload["url"]
        assert os.path.exists(resolve_image_path(url)), url
        return {"image": url, "preview": url}, {"width": payload["width"], "height": payload["height"]}, url

    if kind in FEATURE_ROUTES:
        resp = FEATURE_ROUTES[kind](
            features.FeatureReq(image_path=input_image(node_id, nodes, edges, results), params=params), db=db
        )
        out = {"image": resp["vis_url"], "preview": resp["vis_url"], "json": resp["json_url"]}
        return out, {"num_keypoints": resp["num_keypoints"]}, resp["vis_url"]

    if kind in ("bfmatcher", "flannmatcher"):
        by_handle = {edge.get("targetHandle"): parent for edge, parent in parents(node_id, nodes, edges)}
        json_a, json_b = (results[by_handle[handle]["id"]]["json"] for handle in ("file1", "file2"))
        body = dict(params)
        if kind == "flannmatcher":
            # แปลง index_params / search_params แบบ runners/matching.tsx
            index, search = body.pop("index_params", None), body.pop("search_params", None)
            body["index_mode"] = "AUTO"
            if index not in (None, "AUTO"):
                algorithm = str(index["algorithm"]).upper()
                if "KD" in algorithm:
                    body.update(index_mode="KD_TREE", kd_trees=index.get("trees"))
                elif algorithm == "LSH":
                    body.update(index_mode="LSH", lsh_table_number=index.get("table_number"),
                                lsh_key_size=index.get("key_size"),
                                lsh_multi_probe_level=index.get("multi_probe_level"))
            if search not in (None, "AUTO"):
                body["search_checks"] = search.get("checks")
        handler = matching.match_bf if kind == "bfmatcher" else matching.match_flann
        resp = handler(matching.MatchReq(**given(**{**body, "json_a": json_a, "json_b": json_b})), db=db)
        stats = resp["matching_statistics"]
        numbers = {key: stats.get(key) for key in ("num_raw_matches", "num_good_matches", "num_inliers")}
        out = {"image": None, "preview": resp["vis_url"], "json": resp["json_path"]}
        return out, numbers, resp["vis_url"]

    if kind == "homography-align":
        match_json = results[parents(node_id, nodes, edges)[0][1]["id"]]["json"]
        resp = alignment.alignment_homography(
            alignment.HomographyReq(**given(**{**params, "match_json": match_json})), db=db
        )
        image = resp["output"]["aligned_url"]
        height, width = resp["image_shape"][:2]
        out = {"image": image, "preview": image, "json": resp["json_path"]}
        return out, {"num_inliers": resp["num_inliers"], "width": width, "height": height}, image

    if kind in ("yolo-detect", "yolo-gradcam"):
        # resolveYoloModel (yoloModel.ts) ส่วนที่สอง template นี้ใช้: ไม่มีโหนด train ต่อเข้ามา
        assert all(parent["type"] == "image-input" for _, parent in parents(node_id, nodes, edges)), \
            "spike รองรับเฉพาะ model จาก params (ไม่มี model ส่งมาจากโหนดอื่น)"
        for key in ("confidence", "iou", "image_size"):
            if params.get(key) == "":
                params[key] = 0
        body = {**params, "image_path": input_image(node_id, nodes, edges, results)}
        if kind == "yolo-detect":
            body["class_ids"] = csv_ints(params.get("class_ids"))
            resp = detection.detect_yolo(detection.YOLODetectReq(**given(**body)))
            image = resp["output_image_url"]
            confidences = [box["confidence"] for box in resp["detections"]]
            numbers = {"detection_count": resp["detection_count"],
                       "max_confidence": round(max(confidences, default=0.0), 6),
                       "classes": sorted(box["class_name"] for box in resp["detections"])}
        else:
            body["target_layers"] = csv_ints(params.get("target_layers"))
            body["target_class_ids"] = csv_ints(params.get("target_class_ids"))
            resp = detection.gradcam_yolo(detection.YOLOGradCAMReq(**given(**body)))
            image = resp["overlay_url"]
            numbers = {key: resp[key] for key in ("detection_count", "heatmap_compactness",
                                                  "largest_component_ratio", "energy_in_boxes",
                                                  "active_area_ratio")}
        return {"image": image, "preview": image, "json": resp["json_path"]}, numbers, image

    raise NotImplementedError(f"spike ยังไม่รองรับโหนดชนิด {kind}")


def run_workflow(name, workflow, db):
    print(f"\n=== {name}")
    nodes = {node["id"]: node for node in workflow["nodes"]}
    edges = workflow["edges"]
    graph = {node_id: [edge["source"] for edge, _ in parents(node_id, nodes, edges)] for node_id in nodes}
    results, report = {}, {}
    for node_id in TopologicalSorter(graph).static_order():
        node = nodes[node_id]
        results[node_id], numbers, image = run_node(node, nodes, edges, results, db)
        path = os.path.relpath(resolve_image_path(image), ROOT) if image else "-"
        print(f"{node_id:24} {node['type']:18} success  {json.dumps(numbers, ensure_ascii=False)}")
        print(f"{'':24} image: {path}")
        report[node_id] = {"type": node["type"], **numbers}
    assert len(report) == len(workflow["nodes"])
    return report


def orb_bf_variant(workflow):
    """todo.md T0 ขอกรณี ORB → BFMatcher → Homography ซึ่งไม่มี Official Template: สลับชนิดโหนดจาก template เดิม"""
    variant = json.loads(json.dumps(workflow))
    for node in variant["nodes"]:
        if node["type"] in ("sift", "flannmatcher"):
            node["type"] = {"sift": "orb", "flannmatcher": "bfmatcher"}[node["type"]]
            node["data"]["payload"] = {"params": {}}
    return variant


def main():
    catalog = json.loads((ROOT / "server" / "official_templates.json").read_text(encoding="utf-8"))
    entries = catalog if isinstance(catalog, list) else catalog["templates"]
    workflows = {entry["official_key"]: entry["workflow"] for entry in entries}

    engine = create_engine("sqlite://")
    models.Base.metadata.create_all(engine)
    report = {}
    with Session(engine) as db:
        for name in TEMPLATES:
            report[name] = run_workflow(name, workflows[name], db)
        extra = "ORB → BFMatcher → Homography (ดัดแปลง)"
        report[extra] = run_workflow(extra, orb_bf_variant(workflows[TEMPLATES[0]]), db)
        rows = db.scalar(select(func.count()).select_from(models.AlgorithmResult))
    assert rows > 0, "handler ไม่ได้เขียน results ลง SQLite"

    (RUN_DIR / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nresults rows ใน SQLite ในหน่วยความจำ: {rows}")
    print(f"report: {(RUN_DIR / 'report.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
