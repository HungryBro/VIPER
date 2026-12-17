# todo: Lab ของบทเรียน

แผนและการตัดสินใจ: `tasks/plan.md` (อ้างข้อ 1–23 ในนั้น) · branch `lesson-lab` (จาก `main@5addaa52`) · commit ในเครื่องได้ ห้าม push ห้าม merge

**ตรวจทุกงาน**
- `scripts/check.sh` ต้องได้ `CHECK PASS`
- `npx tsc -b` ต้องไม่มี error
- `ui_checks.py`, `ui_checks_phase3.py` และ `ui_checks_touch.py` ต้องผ่านเท่าเดิมหรือมากกว่า

**เบราว์เซอร์**
- ใช้ฐานชั่วคราว `viper_course_tmp` ตามวิธีใน plan
- ตรวจ `/api/auth/me` ก่อนทุกบทบาท และห้ามใช้ id 4
- ทดสอบที่จอ 1440/375 ทั้งธีมมืดและสว่าง
- เก็บภาพที่ `outputs/lesson-lab/`

**ทุกงาน**
- skill: `agent-skills:incremental-implementation`, `agent-skills:test-driven-development` (งาน BE), `agent-skills:frontend-ui-engineering` (งาน UI), `agent-skills:security-and-hardening` (งานที่มี ★) และ `anthropic-skills:built-in-browser`
- จบด้วย commit ภาษาไทย 1 ก้อน และเขียน "ผลตรวจ" ใต้งานนั้น

## ระยะ 0: เตรียม

### [x] T0 เตรียมและ spike ตัวรันกราฟบน server
- [x] สร้าง branch `lesson-lab` จาก `main` (5addaa52) แล้ว commit การย้ายแผนคอร์สไป `tasks/archive/course-system/` พร้อม `tasks/plan.md` และ `tasks/todo.md` ฉบับนี้
- [x] รัน `scripts/check.sh` เก็บผลเป็นเส้นฐาน (BE ผ่าน 436, SURF ล้ม 15, node --test 12)
- [x] **Spike** (ทำในไฟล์ทดลอง `scripts/spike_server_runner.py` ไม่ต้อง commit โค้ดเข้า server) ให้รัน workflow ที่ได้จาก Template บน server โดยเรียกฟังก์ชันเดียวกับ router เดิม (ไม่ยิง HTTP หาตัวเอง) ให้ครบ 2 กรณี:
  - ORB → BFMatcher → Homography Align
  - Image Input → YOLO Detect (ใช้ model ที่มีใน `models/`)
  - แล้วเทียบผล (จำนวน keypoints, good matches, จำนวน box) กับผลที่หน้าเว็บรันได้จาก workflow เดียวกัน *(เทียบกับหน้าเว็บด้วย Template "Homography Estimation" (SIFT → FLANN) และ "Shapes — Detection & XAI" ส่วนกรณี ORB → BFMatcher รันบน server อย่างเดียว)*
- [x] จดใต้ผลตรวจ:
  - ค่าแต่ละชนิดส่งต่อระหว่างโหนดอย่างไร (image url, feature json, match json, dataset, model)
  - ชนิดโหนดไหนรันบน server ได้หรือไม่ได้ และทำไม
- [x] ถ้าทำไม่ได้ หรือผลต่างจากหน้าเว็บเกินช่วงคลาดเคลื่อน ให้ **หยุดรายงาน** ก่อนเริ่ม T1
- ขนาด: S

#### ผลตรวจ T0 (29 พ.ย. 2569, branch `lesson-lab` จาก `main@0cafe53a`)

**ข้อสรุป: ตัวรันกราฟบน server ทำได้** ค่าตัวเลขที่เทียบกับหน้าเว็บต่าง 0% ทุกค่า และไม่ต้องแก้โค้ด server เพื่อรัน spike ขอบเขตที่พิสูจน์แล้วคือ image-input, sift, flannmatcher, homography-align, yolo-detect และ yolo-gradcam (ORB และ BFMatcher รันบน server ผ่าน แต่ยังไม่ได้เทียบกับหน้าเว็บ) ชนิดที่เหลือประเมินจากโค้ดเท่านั้น

##### เส้นฐาน (`scripts/check.sh` ก่อนเริ่ม)
CHECK PASS · BE ผ่าน 436, ล้ม 15 (SURF ทั้งหมด อยู่ในรายการที่อนุญาต) · lint error 0, warning 0 · build ผ่าน · node --test ผ่าน 12

##### การส่งค่าระหว่างโหนด
Path อ้างจาก `my-react-flow-app/src/lib/` โดย `result` คือ `data.payload.result {image, preview, json}` (`nodeResult.ts:22`) workflow ที่บันทึกก่อนมี `result` ถูกเติมด้วย `legacyResult` (`nodeResult.ts:36`)

| ชนิดค่า | ต้นทางเขียนอะไร | ปลายทางอ่านอะไร |
|---|---|---|
| image | `result.image` = `/static/...` หรือ URL เต็มของ backend และ `result.preview` (features.tsx:92, alignment.tsx:108, detection.tsx:45, classification.tsx:192, nodeResult.ts:36–61 สำหรับ image-input จาก template) | feature, brisque, otsu, snake, yolo-detect, gradcam อ่าน `result.image` ของ parent ตัวแรกตามลำดับ edges ที่มีค่า (`findInputImage`, runners/utils.tsx:36–52) · **psnr, ssim อ่าน `result.preview`** ตาม handle `input1`/`input2` (quality.tsx:75–100, utils.tsx:62–66) · classification-evaluation อ่าน `result.image` ของ image-input (evaluation.tsx:62) |
| images | `payload.dataset_images [{name, path, url, width, height}]` ไม่มี `result` | yolo-dataset อ่านจาก parent ชนิด multi-image-input รวมกับ `annotations_by_image` (key = `image.path`) และ `class_names` ของตัวเอง ส่ง `image_path` = `path` หรือ `url` (yoloDataset.tsx:13–38) |
| feature | `result.json` = `json_url` เพราะ response ไม่มี `json_path` (features.tsx:92) · `result.image` = ภาพ keypoint | matcher อ่าน `result.json` ตาม handle `file1`/`file2` (matching.tsx:21, 34–35, 70–71) ชนิดสองฝั่งต้องตรงกัน และ ORB เทียบ `payload.params.WTA_K` (matching.tsx:59–60) alignment ไม่อ่าน feature โดยตรง |
| match | `result.json` = `resp.json_path` ที่ลงท้าย `.json` (matching.tsx:163, nodeResult.ts:55–58) ไม่มี `result.json` อื่น | homography, affine อ่าน `result.json` ของ parent ตัวแรก (alignment.tsx:16–18, 50) · ส่ง `ransac_thresh`, `confidence`, `refine_iters` ด้วยเสมอ แต่ `HomographyReq` ทิ้งค่าเหล่านี้ |
| mask | otsu: `result.image` = ภาพ binary (classification.tsx:82–85) · snake: ภาพ overlay ถ้าไม่มีใช้ mask (classification.tsx:192) | โหนดประมวลผลภาพปฏิเสธ parent ชนิด mask (`producesNoImage`) เหลือแค่ save-image, save-json |
| metric | brisque, psnr, ssim: `payload.json` / `output` ไม่มี `result` (quality.tsx) · evaluation: `payload.evaluation_result` และ `result.json` (evaluation.tsx:89, 114) | ไม่มีโหนดคำนวณต่อ มีแค่ save-image, save-json (saver.ts:133–140 อ่าน `json`, `json_url`, `json_path`) |
| dataset | `payload.dataset_yaml` (path เต็มบน server) และ `result.json` (yoloDataset.tsx:50–53) | yolo-train อ่าน `dataset_yaml` ของ parent ตัวใดก็ได้ที่มีค่า ถ้าไม่มีใช้ `params.dataset_yaml` (detection.tsx:19–26, 83) · detection-evaluation อ่านจาก parent ชนิด yolo-dataset (evaluation.tsx:105) · classification-evaluation อ่าน `class_names`, `annotations_by_image` และต้องมี `status=success` (evaluation.tsx:62–69) |
| model | `payload.best_model_path` และ `model_path` (detection.tsx:41–42) ไม่ได้ส่งผ่าน `result` | detect, gradcam: `resolveYoloModel` (yoloModel.ts:10–23) = `best_model_path` ของ parent yolo-train → `best_model_path` หรือ `model_path` ของ parent อื่น (รวม yolo-detect ที่ต่อเป็นทอด) → `params.model_path` → `models/yolo11n.pt` · evaluation ต้องมี parent ชนิด yolo-train (evaluation.tsx:69, 106) |

##### เทียบผลกับหน้าเว็บ
บัญชี id 2 role admin (ตรวจ `/api/auth/me` ก่อนเปิด Lab) กด Start ใน Lab ครั้งเดียวต่อ Template และอ่านค่าจาก payload ของโหนด ส่วน spike รัน 3 รอบ ได้ค่าตัวเลขเท่ากันทุกรอบ

| โหนด | ค่า | หน้าเว็บ | server | ต่าง % |
|---|---|---|---|---|
| SIFT (Ref) | keypoints | 500 | 500 | 0 |
| SIFT (Target) | keypoints | 89 | 89 | 0 |
| FLANN | raw / good / inliers | 500 / 30 / 30 | 500 / 30 / 30 | 0 |
| Homography | inliers, ขนาดภาพ | 30, 512×288 | 30, 512×288 | 0 |
| YOLO Detect | จำนวน box | 3 (circle, square, triangle) | 3 (ชนิดเดียวกัน) | 0 |
| YOLO Detect | confidence สูงสุด | 0.990598 | 0.990598 | 0 |
| Grad-CAM | จำนวน box | 3 | 3 | 0 |
| Grad-CAM | compactness / largest / in-box / active area | 0.984115 / 0.999482 / 0.962293 / 0.009429 | เท่ากัน | 0 |

กรณีเพิ่มตาม T0 (ดัดแปลงจาก template Homography เพราะไม่มี Official Template แบบนี้ **ไม่ได้เทียบกับหน้าเว็บ**): ORB 505 / 476 keypoints → BFMatcher good 106, inliers 42 → Homography inliers 42

**ภาพผลลัพธ์** (SSIM ระหว่างไฟล์ของหน้าเว็บกับของ spike): YOLO Detect, Grad-CAM overlay, Homography และภาพ keypoint ของ Ref = 1.0 (พิกเซลตรงกัน) · ภาพ keypoint ของ Target = 0.901 · ภาพเส้น match = 0.967 โดยตัวเลขตรงกันทั้งหมด

**ข้อจำกัดของการเทียบ:** ผล SIFT, FLANN และ Homography ที่หน้าเว็บได้ เป็นไฟล์ cache ใน `outputs/features/` จากการรันก่อนหน้า (mtime เก่า) ส่วน YOLO และ Grad-CAM คำนวณใหม่

ภาพหน้าจอ: `outputs/lesson-lab/T0__homography-estimation__1440__dark.png`, `outputs/lesson-lab/T0__shapes-detection-xai__1440__dark.png` (viewport 1440×900 ไฟล์ถูกย่อเป็น 800×500 ตามขนาด Browser pane)

##### ความเป็นไปได้รายโหนด (กลุ่มที่เปิดอยู่ 22 ชนิด)
"ฟังก์ชันเดิม" = เรียก handler ของ router ตรง ๆ ได้ · handler ที่รับ `db` เขียนตาราง `results`

| ชนิด | รันบน server | ต้องแยกฟังก์ชัน / เงื่อนไข | ส่วนที่มีเฉพาะเบราว์เซอร์ | หลักฐาน |
|---|---|---|---|---|
| image-input | ได้ (อ่านค่าอย่างเดียว) | ไม่ต้อง | อัปโหลดไฟล์ (เสร็จก่อนรัน) | รันแล้ว |
| multi-image-input | ได้ (อ่านค่าอย่างเดียว) | ไม่ต้อง | อัปโหลดไฟล์ | โค้ด |
| sift, orb | ได้ | ไม่ต้อง (`extract` เป็น closure ดึงจาก `router.routes`) | ไม่มี | รันแล้ว |
| surf | **ไม่ได้บนเครื่องนี้** ทั้งหน้าเว็บและ server | OpenCV build นี้ตัด SURF ออก (`cv2.error ... patented`) | ไม่มี | เทสต์เส้นฐานที่ล้ม |
| bfmatcher, flannmatcher | ได้ | ถ้าเรียก adapter ตรงต้องใช้ส่วนประกอบผลใน `_match_response` ด้วย · การแปลง `index_params` / `search_params` อยู่ใน TypeScript (matching.tsx) ต้องเขียนซ้ำ | การแปลงพารามิเตอร์ | รันแล้ว |
| homography-align | ได้ | `inject_shape_info` อยู่ใน router | ไม่มี | รันแล้ว |
| affine-align | ได้ | เหมือน homography และ runner เติมค่า default (`Number(x) \|\| 3.0` เป็นต้น) | การเติม default | โค้ด |
| otsu, snake | ได้ (`classify_otsu`, `classify_snake`) | ไม่ต้อง · ค่า default ของ `OtsuReq` ต่างจาก adapter จึงต้องผ่าน request model | ไม่มี | โค้ด |
| brisque, psnr | ได้ | ไม่ต้อง · psnr ต้องส่ง `result.preview` | ไม่มี | โค้ด |
| ssim | ได้ | ถ้าเรียก adapter ตรงต้องแยก `default_params` ออกจาก `quality_ssim` | ไม่มี | โค้ด |
| yolo-dataset | ได้ (`create_yolo_dataset`) | ไม่ต้อง · server สร้างใหม่จาก payload ได้ และแบ่ง train/val คงที่ (`Random(7)`) | การวาด annotation (เก็บใน `annotations_by_image` แล้ว) | โค้ด |
| yolo-train | **ไม่รันตอนตรวจ** | ใช้ model จากงานเทรนเดิม (ด้านล่าง) | ไม่มี | โค้ด |
| yolo-detect, yolo-gradcam | ได้ | ไม่ต้อง · `resolveYoloModel` และการแปลง csv ต้องเขียนซ้ำ | การเลือก model และแปลง csv | รันแล้ว (เฉพาะ model จาก params) |
| detection-evaluation | ได้ (`detection_evaluation`) | ไม่ต้อง | ไม่มี | โค้ด |
| classification-evaluation | ได้ ทั้งโหมด yolo และ file | ไม่ต้อง · โหมด file ใช้ `payload.evaluation_input` | อ่านไฟล์ JSON ที่เลือก (เก็บใน payload แล้ว) | โค้ด |
| save-image, save-json | ไม่ต้องรัน (`runsInPipeline: false`) | นับเฉพาะคะแนนโครงสร้าง | ดาวน์โหลดไฟล์ | โค้ด |

**YOLO Train ตอนตรวจ:** payload ของโหนดมี `training_progress.job_id` อยู่แล้ว (detection.tsx:55–76) ตัวรันจึงไม่เทรน แต่หา `job_id` ในตาราง `training_jobs` (T5) ตรวจว่าเจ้าของและบทตรงกับงานที่ส่งและสถานะ success แล้วใช้ `model_path` **จาก DB** เป็นค่า model ของโหนด ห้ามเชื่อ `best_model_path` จากเบราว์เซอร์ ตอนนี้ `_training_jobs` อยู่ในหน่วยความจำและไม่เก็บเจ้าของ

##### ข้อเสนอสำหรับ T7: `server/workflow_runner.py`
1. `run_graph(workflow, *, out_root, resolve_input, resolve_model) -> {node_id: NodeOutput(result, metrics, image_path)}` topological sort ด้วย `graphlib` รักษาลำดับ edges ไว้ (ใช้เลือก parent ตัวแรก) กราฟมีวงหรือชนิดไม่รองรับให้ error พร้อมชื่อโหนด และมีจุดเช็กเวลาระหว่างโหนด
2. dict `ชนิดโหนด -> ฟังก์ชัน` ตัวละไม่กี่บรรทัด ใช้ request model เดิมเพื่อได้ค่า default และการตรวจขอบเขตเดียวกัน
3. **เรียก adapter ไม่เรียก handler:** handler เขียนลง `OUT` (สาธารณะ) เสมอ รับเฉพาะไฟล์ใต้ `OUT` และเขียนตาราง `results` ส่วน adapter รับ `out_root` / `out_dir` ได้ ต้องย้าย logic เล็ก ๆ ใน router (`_match_response`, `inject_shape_info`, `default_params` ของ ssim) ให้ใช้ร่วมกัน · spike พิสูจน์ที่ระดับ handler เท่านั้น **ยังไม่ได้ลอง adapter กับ `out_root` นอก `OUT`** (adapter ของ matcher และ homography ประกอบ URL `/static/...` เอง ตัวรันต้องใช้ path จริงแทน)
4. กติกาที่ย้ายจาก TypeScript (การแปลง FLANN, csv, `''` → 0, `resolveYoloModel`, psnr/ssim ใช้ preview, การตรวจชนิด input ตาม `producesNoImage`) ต้องมีเทสต์ และเทสต์เทียบรายการชนิดกับ `nodeCatalog.ts`
5. เทสต์หลัก: รัน Official Template สองตัวนี้แล้วได้ค่าตามตารางด้านบน

##### ความเสี่ยงใหม่
| ความเสี่ยง | ผลกระทบ | ข้อเสนอ |
|---|---|---|
| `resolve_image_path` รับเฉพาะไฟล์ใต้ `OUT` (utils_io.py `_inside_out`) และ `_resolve_model` รับ model เฉพาะ `models/` กับ `OUT/detection/train` ขัดกับแผนที่เก็บไฟล์ของบทและผลเฉลยนอก `/static` | สูง | T7 เรียก adapter ด้วย path ที่ตรวจสิทธิ์แล้ว และเพิ่มโฟลเดอร์ model ของบทแบบจำกัด ต้องตัดสินใจที่เก็บก่อน T1 |
| FLANN ไม่คงที่เมื่อรันซ้ำใน process เดียว (ทดลอง 200 รอบ): KD-tree ratio 0.4 ได้ good 30–31, ratio 0.75 ได้ 57–59, **LSH (ORB) ได้ 79–100** | สูงสำหรับ ORB+FLANN (แกว่งเกิน ±10%) | ทดลองตั้ง `cv2.setRNGSeed` ก่อน match ใน T7 (ยังไม่ได้ลองว่าได้ผลกับ FLANN) ถ้าไม่ได้ผลให้ขยายช่วงคลาดเคลื่อนของโหนดนี้ |
| `drawKeypoints` / `drawMatches` ใช้สีสุ่ม ภาพเดียวกันวาดสองครั้งได้ SSIM 0.86 | สูงถ้าใช้ SSIM กับ sift, orb, matcher | ไม่เทียบ SSIM กับโหนด feature และ match หรือกำหนดสีตอนตรวจ |
| cache ของ feature ใช้ชื่อไฟล์ + mtime + พารามิเตอร์ ไม่รวมโฟลเดอร์หรือเนื้อไฟล์ (extraction.py) และการเขียน cache ไม่ atomic | กลาง เมื่อตรวจพร้อมกัน N งาน หรือไฟล์ของบทชื่อซ้ำ | ใช้ `out_root` แยกต่องานตรวจ หรือตั้งชื่อไฟล์ที่เก็บแบบไม่ซ้ำ |
| ปุ่ม run all ของหน้าเว็บเรียงตาม `order` ของชนิด ไม่ใช่ topological (FlowCanvas.tsx:522) กราฟอย่าง Homography → SIFT จะรันบน server ได้ แต่หน้าเว็บ run all ไม่ได้ | ต่ำ | ตัวรันใช้ topological ต่อไป (เป็นผลที่ถูกต้องของกราฟ) |
| SURF ใช้ไม่ได้ใน OpenCV build นี้ แต่ยังเลือกได้ในคลังโหนด | กลาง ถ้าผู้สอนใส่ในเฉลย | การรันเฉลย (T8) จะ fail พร้อมชื่อโหนด ควรเตือนผู้สอนใน T4 |
| ยังไม่ได้ทดสอบการรันกราฟหลายงานพร้อมกันจาก thread (YOLO, Grad-CAM, FLANN) | ยังไม่ทราบ | ทดสอบใน T9 ก่อนใช้ค่า N = 4 |

##### สิ่งที่ทำระหว่างตรวจ
- เปิด backend :8000 กับฐานจริงชั่วคราวเพื่อเทียบผล แล้วปิดแล้ว (ตอนนั้น `server/` เหมือน `main` ทุกไฟล์ จึงไม่มีตารางใหม่) การรันใน Lab เพิ่ม log และแถว `results` ตามปกติ และสร้างไฟล์ผล YOLO กับ Grad-CAM 5 ไฟล์ใต้ `outputs/detection/` ไม่ได้บันทึก Template
- spike ใช้ SQLite ในหน่วยความจำ และเขียนเฉพาะใต้ `outputs/lesson-lab/spike/run-*/`


## ระยะ 1: ไฟล์ของบท

### [x] T0b ★ ที่เก็บไฟล์ถาวร `storage/`, ย้ายปก Template และสคริปต์สำรอง/ย้ายเครื่อง (plan ข้อ 24, 25)
- เกณฑ์รับ
  - [x] `utils_io.py` เพิ่ม `STORAGE_DIR` (env `VIPER_STORAGE_DIR` ค่าเริ่มต้น `<repo>/storage`) และ `PRIVATE_CACHE_DIR = OUT/private` แล้วเพิ่ม `storage/` ใน `.gitignore`
    - helper `store_bytes(subdir, data, ext)` คืน key แบบ relative (uuid) ห้ามเก็บ path เต็มใน DB
    - helper `materialize(key)` คัดลอกไฟล์จาก storage ไป `outputs/private/<uuid>/` ถ้ายังไม่มี แล้วคืน path ที่ handler เดิมอ่านได้
    - ทั้งสอง helper ต้องกัน path หนีโฟลเดอร์แบบเดียวกับ `_inside_out`
  - [x] middleware ใน `server/main.py:112` ตอบ 404 ให้ทุกคำขอที่ขึ้นต้นด้วย `/static/private/` และมีเทสต์
  - [x] ภาพปก Template:
    - `upload_template_cover` (`templates.py:484`) บันทึกลง `storage/template_covers/`
    - `cover_url` ใหม่เป็น `/api/templates/{id}/cover` ซึ่งส่งไฟล์เมื่อผู้ขอมองเห็น Template นั้น (ใช้ `_get_visible_template`) ไม่งั้นตอบ 404 และส่ง `nosniff` กับ `Cache-Control: private`
    - ปกของ Official (`/static/samples/covers/...` ที่อยู่ใน git) คงเดิม
  - [x] สคริปต์ `scripts/migrate_covers_to_storage.py` ย้ายไฟล์เดิมใน `outputs/template_covers/` (ตอนนี้ 2 ไฟล์) แล้วแก้ `cover_url` ในตาราง templates:
    - มีโหมด `--dry-run`
    - รันซ้ำแล้วไม่พัง
    - เก็บไฟล์เดิมไว้จนกว่าผู้ใช้สั่งลบ
    - ให้รันกับฐานชั่วคราวเท่านั้น ส่วนฐานจริงรันตอน merge ตามคำสั่งผู้ใช้
  - [x] `scripts/backup.sh <ไฟล์ปลายทาง.tar.gz>` รวม pg_dump (ผ่าน `docker exec viper_postgres`) กับโฟลเดอร์ `storage/` และ `scripts/restore.sh <ไฟล์>` คืนลงฐานและโฟลเดอร์ที่ระบุ:
    - restore ต้องถามยืนยันก่อนทับ
    - มีโหมด `--target-db` เพื่อลองคืนลงฐานอื่น
    - ห้ามทับ `viper_db` ระหว่างทดสอบ
  - [x] เทสต์:
    - ปกของ Template แบบ Private เปิดได้เฉพาะเจ้าของและ admin
    - ปกของ Template ที่ถูกลบได้ 404
    - `/static/private/...` ได้ 404
    - `materialize` ด้วย key ที่มี `..` ได้ ValueError
    - ลองรัน backup แล้ว restore ลงฐานชั่วคราวอีกตัวแล้วข้อมูลครบ (ตรวจในเครื่อง ไม่ต้องอยู่ใน check.sh)
- ไฟล์: `server/utils_io.py`, `server/main.py`, `server/routers/templates.py`, `scripts/migrate_covers_to_storage.py`, `scripts/backup.sh`, `scripts/restore.sh`, `tests/test_storage.py`, `.gitignore`
- ขึ้นกับ: T0 · ขนาด: L (ถ้าเกิน 5 ไฟล์ต่อ commit ให้แยกเป็น T0b-1 storage + ปก และ T0b-2 สคริปต์ backup/restore)

#### ผลตรวจ T0b (29 พ.ย. 2569, branch `lesson-lab`, commit `ff9f7bae` และ `378b6c81`)

**เปลี่ยน**
- `server/utils_io.py`: `STORAGE_DIR`, `PRIVATE_CACHE_DIR`, `storage_path`, `store_bytes`, `materialize` (ปลายทางคือ `outputs/private/<key>`) และ `reencode_cover` (คืน bytes) ส่วน `save_reencoded_cover` ทำงานเหมือนเดิม
- `server/main.py`: ALTER เพิ่ม `templates.cover_key` และ middleware ตอบ 404 ให้ `/static/private/`
  - middleware เทียบ `scope["path"]` หลังตัด `//`, `.`, `..` และไม่สนตัวพิมพ์ เพราะทดลองแล้วว่าการเช็ก prefix กับ `url.path` ตรง ๆ รั่วทาง `/static//private`, `%2F..%2F`, `%3F` และ `/static/Private` (ดิสก์ macOS ไม่แยกตัวพิมพ์)
- `server/routers/templates.py`: `POST /api/templates/{id}/cover` เก็บใน `storage/template_covers/` และ endpoint ใหม่ `GET /api/templates/{id}/cover` ส่วน `TEMPLATE_COVERS_DIR` คงไว้เป็นตำแหน่งเดิมของปกก่อนย้าย
- `server/models.py` (`cover_key`), `.gitignore` (`/storage/`), `tests/conftest.py` (`VIPER_STORAGE_DIR` ของเทสต์เป็นโฟลเดอร์ชั่วคราว)
- เทสต์เดิมแก้เฉพาะค่าที่คาด: `test_templates_api.py` (รูปแบบ `cover_url` และตรวจชนิดภาพจาก `content-type` แทนนามสกุลใน URL), `test_schema_columns.py` (รายการคอลัมน์มี `cover_key`)
- สคริปต์ใหม่: `scripts/migrate_covers_to_storage.py`, `scripts/backup.sh`, `scripts/restore.sh`
  - `backup.sh` ใช้ชื่อฐานจาก `DATABASE_URL` (env หรือ `.env`) ไม่ใช่ `$POSTGRES_DB` จึงทดลองกับฐานชั่วคราวได้ และปฏิเสธปลายทางใต้ `outputs/`
  - `restore.sh` ไม่ทับฐานหรือโฟลเดอร์ที่มีข้อมูลในทุกกรณี (เข้มกว่า "ถามยืนยันก่อนทับ") และให้พิมพ์ชื่อฐานยืนยันเมื่อปลายทางคือ `viper_db`

**ผลตรวจ**
- `test_storage.py` + `test_templates_api.py` ผ่าน 45/45 (เทสต์ใหม่ 22) · `check.sh` CHECK PASS (BE ผ่าน 458 = 436 + 22, SURF ล้ม 15, node --test 12) · `npx tsc -b` ไม่มี error · `ui_checks.py` 19/19 (ข้าม A4e/A4f), `ui_checks_phase3.py` 23/23, `ui_checks_touch.py` 19/19
- migrate กับ `viper_course_tmp` (เพิ่มแถวปกแบบเดิม 2 แถว ตอนนั้นฐานยังไม่มี `cover_key`): dry-run บอกว่าจะย้าย 2 แถวและไม่เขียนอะไร · รันจริงย้าย 2 แถว `updated_at` คงเดิม · รันซ้ำ 0 แถว · ไฟล์ใน `outputs/template_covers/` checksum เดิม · รันกับ `viper_db` โดยไม่ใส่ `--yes-real-db` แล้วหยุด
- backup `viper_course_tmp` ได้ `manifest.txt`, `db.sql`, `storage/` (2 ไฟล์) สิทธิ์ 0600 · restore ลง `viper_restore_test` กับโฟลเดอร์ชั่วคราว:

| ตาราง | users | templates | courses | lessons | enrollments |
|---|---|---|---|---|---|
| ต้นทาง | 6 | 11 | 1 | 2 | 1 |
| หลัง restore | 6 | 11 | 1 | 2 | 1 |

  - storage ตรงกับต้นทาง (`diff -r`) · ปกจากโฟลเดอร์ที่ restore เปิดได้ตามสิทธิ์ (Private: เจ้าของและ admin 200, คนอื่นและผู้เยี่ยมชม 404 · Public: ทุกคน 200)
  - ปฏิเสธถูกต้อง: ไฟล์ backup ซ้ำ, storage ไม่ว่าง, ฐานไม่ว่าง, ไฟล์สำรองที่มี `../`
  - **ลบฐาน `viper_restore_test` แล้ว**
- เบราว์เซอร์ 24/24: บัญชี 101, 102, 104 และผู้เยี่ยมชม ตรวจ `/api/auth/me` ทุกครั้ง · เจ้าของอัปโหลดใน `/templates` แล้วเห็นปก · คนอื่นเปิด URL ปก Private ได้ 404 · ปก Official ขึ้นครบ 9 · 1440/375 มืด/สว่าง ทุกแท็บ ทุก `img.template-cover` มี `naturalWidth > 0` และ console ไม่มี error (ยกเว้น 401 ของผู้เยี่ยมชม)
  - ใช้ uvicorn จริง (ในโปรเซสของสคริปต์ตรวจ, `current_database()` = `viper_course_tmp`) กับ vite :5173 แทน `context.route` เพราะ `context.route` ไม่ส่งเนื้อไฟล์ของ multipart และปิดแล้วหลังตรวจ
- ภาพ 34 ภาพ: `outputs/lesson-lab/T0b__*`
- ฐานจริง `viper_db` ยังไม่มีคอลัมน์ `cover_key` และไม่ได้สร้าง `storage/` จริง

**คำสั่งสำหรับฐานจริง (รันตอน merge เมื่อผู้ใช้สั่ง ปิด backend ก่อน)**
```bash
scripts/backup.sh ~/viper-before-storage.tar.gz
```
```bash
.venv/bin/python scripts/migrate_covers_to_storage.py --dry-run --yes-real-db
```
```bash
.venv/bin/python scripts/migrate_covers_to_storage.py --yes-real-db
```

**พบเพิ่ม / ยังเปิดอยู่**
- **ปกเดิมยังเปิดได้โดยไม่ต้อง login** ที่ `/static/template_covers/<ชื่อไฟล์>` จนกว่าจะลบไฟล์เดิมใน `outputs/template_covers/` (งานนี้ห้ามลบ ต้องรอผู้ใช้สั่งหลังย้ายฐานจริงและตรวจแล้ว)
- **(มีมาก่อนงานนี้) dump ของฐานจริงอยู่ใน `outputs/backups/`** (`viper_db_before_courses*.sql`) ซึ่ง `/static` เสิร์ฟโดยไม่ต้อง login ควรย้ายออกจาก `outputs/`
  - **แก้แล้ว (29 พ.ย. 2569):** ย้าย `outputs/backups/` ทั้งโฟลเดอร์ไป `~/viper-backups/` แล้ว (86 ไฟล์ SHA-256 ตรง) และ `server/main.py` ตอบ 404 ให้ `/static/backups` (ต้นงาน T1)
- เปลี่ยนปกแล้ว หน้าเว็บยังแสดงภาพเก่าจนกว่าจะ reload เพราะ `cover_url` เป็นค่าเดิม (ตรวจแล้ว: หลังบันทึกยังเป็นภาพเก่า หลัง reload เป็นภาพใหม่) ส่วนการเปลี่ยนหน้าภายในแอปภายใน `max-age=300` ยังไม่ได้ทดสอบ
- `materialize` ยังไม่มีผู้เรียกจนกว่าจะถึง T1/T7 และไฟล์ใน `outputs/private/` ยังส่งเข้า handler ประมวลผลได้ถ้ารู้ path (ชื่อเป็น uuid) T7 ต้องตรวจสิทธิ์ก่อนบอก path ใด ๆ
- ยังไม่ได้ทดสอบ: ช่องยืนยันของ `restore.sh` เมื่อปลายทางคือ `viper_db` (ไม่ได้รัน restore กับชื่อฐานจริง), restore บนเครื่องอื่น, backup ฐานจริง
- `viper_course_tmp` มี Template ทดสอบ "T0b …" ค้างอยู่ โดยไฟล์ปกอยู่ในโฟลเดอร์ชั่วคราว ปกของแถวเหล่านี้จะ 404 ในการตรวจครั้งหน้า


#### Q249 (15 ธ.ค. 2569): backup/restore รวม `outputs/uploads/` (เตรียม deploy)
- [x] `backup.sh` ใส่ `uploads/` ใน archive และ `uploads_files` ใน manifest · `restore.sh` มี `--target-uploads` · เทสต์ `tests/test_backup_scripts.py` (docker ปลอม) และลองจริง `viper_course_tmp` → `viper_restore_q249` (ลบฐานแล้ว)
- ยังไม่ได้ตรวจ: backup ของ `viper_db` กับ `outputs/uploads/` จริง (413 ไฟล์), restore บนเครื่องอื่น, เปิด Template/draft ที่อ้าง `/static/uploads/...` บน server หลัง restore
- ข้อจำกัด: โฟลเดอร์ปลายทาง uploads ต้องชื่อ `uploads` จึงจะตั้ง `N2N_OUT` ชี้ได้ (สคริปต์ไม่บังคับ แค่พิมพ์บอก) · `outputs/` ส่วนอื่นไม่สำรอง

#### Q268–Q270 (17 ธ.ค. 2569): ก่อน deploy (ผู้ใช้สั่ง)
- [x] Q268 ช่อง "จำนวนงานเทรน YOLO พร้อมกัน" เตือนว่ามากกว่า 1 ผลเทรนอาจไม่เหมือนเดิม (Q105 ยังไม่แก้) บน VM ใช้ 1
- [ ] Q269 รันเฉลยใหม่ทุกบทที่ใช้ Template YOLO บน VM หลัง restore (แสดงรายการบทให้ผู้ใช้ดูก่อน)
- Q270 งานค้างที่ไม่บล็อก deploy ทำหลัง deploy: `/submissions` เดิม (T10), Q101/Q104, Q217, snake MemoryError, เหตุผล 0%, pagination `/submissions`, draft ตอนสลับบัญชี

#### Q250–Q251 (15 ธ.ค. 2569): บัญชีในหน้าผู้ใช้ (ผู้ใช้สั่ง)
- ปล่อยไว้ก่อน เคลียร์ทีเดียวตอน deploy: บัญชีทดสอบ T23 (แบนอยู่, ลบด้วย SQL หลัง backup) และพิจารณาซ่อนบัญชีระบบ VIPER Official จากรายการ (ห้ามลบ เป็นเจ้าของ template Official)
- ยังไม่ได้ตรวจ: แถวอื่นใน `viper_db` ที่อ้างบัญชี T23

### [x] T1 ★ Backend: ไฟล์ของบท
- เกณฑ์รับ
  - [x] model `LessonAsset` ตาม plan (kind, source, deleted_at) เก็บไฟล์ด้วย `store_bytes` ใน `storage/lesson_assets/<lesson_id>/` (plan ข้อ 24) โดย DB เก็บเฉพาะ key
  - [x] endpoints:
    - `POST /api/lessons/{id}/assets` (อัปโหลด เฉพาะผู้จัดการ)
    - `POST /api/lessons/{id}/assets/link`
    - `GET /api/lessons/{id}/assets` (ผู้จัดการ + ผู้ลงทะเบียน active)
    - `GET /api/lesson-assets/{asset_id}/file` (ตรวจสิทธิ์ก่อนส่งไฟล์ ส่ง `X-Content-Type-Options: nosniff` และ `Content-Disposition` ให้ PDF/docx/pptx/zip)
    - `DELETE /api/lesson-assets/{asset_id}` (soft delete)
  - [x] ตรวจชนิดไฟล์จากเนื้อไฟล์แบบ `checked_upload_extension` ไม่เชื่อนามสกุล:
    - ภาพ jpg/png/webp และ PDF ไม่เกิน 20 MB
    - zip ไม่เกิน 200 MB ตรวจว่าเป็น zip จริงและไม่มี path หนีโฟลเดอร์ (zip slip)
    - docx/pptx ไม่เกิน 20 MB
    - **`.pt` ต้องถูกปฏิเสธเสมอ (422)**
    - ลิงก์ต้องเป็น http/https เท่านั้น
  - [x] audit `lesson_asset.create` และ `lesson_asset.delete`
  - [x] เทสต์:
    - ผู้เรียนที่ไม่ได้ลงทะเบียน, ผู้เยี่ยมชม และผู้สอนคนอื่นเปิดไฟล์ไม่ได้ (404)
    - ผู้ลงทะเบียน active เปิดได้ ผู้ที่ยกเลิกแล้วเปิดไม่ได้
    - ไฟล์ไม่อยู่ใต้ `/static` (ขอผ่าน `/static/...` แล้วได้ 404)
    - `.pt` ได้ 422 และไฟล์ที่ปลอมนามสกุลได้ 422
    - zip ที่มี `../` ได้ 422
    - ลิงก์ `javascript:` ได้ 422
    - ลบแล้วหายจากรายการ
- ไฟล์: `server/models.py`, `server/schemas.py`, `server/routers/courses.py` (หรือ `lesson_assets.py` ใหม่), `server/utils_io.py`, `tests/test_lesson_assets.py`
- ขึ้นกับ: T0 · ขนาด: M

#### ผลตรวจ T1 (29 พ.ย. 2569, branch `lesson-lab`, commit `2acc29f6` และ `658d8292`)

**ต้นงาน: แก้ 3 ข้อจาก T0b** (`2acc29f6`)
- `BLOCKED_STATIC_PREFIXES = ("/static/private", "/static/backups")` ใช้ normpath + casefold เดิม มีเทสต์ที่สร้างไฟล์จริงใต้ `outputs/backups/` แล้วลบเฉพาะที่เทสต์สร้าง
- `cover_url` เป็น `/api/templates/{id}/cover?v=<สุ่ม 8 ตัว>` ทั้งตอนอัปโหลดและในสคริปต์ย้าย (`new_cover_url`) endpoint ไม่อ่าน `v` · **คง `max-age=300`** ไม่ได้ยืด เพื่อให้ cache ของคนที่ถูกถอนสิทธิ์ (เปลี่ยนเป็น Private หรือลบ) หมดอายุเร็ว
- แก้ผลตรวจ T0b เรื่อง dump (ย้ายไป `~/viper-backups/` แล้ว)

**T1** (`658d8292`)
- ตาราง `lesson_assets` (`LessonAsset`, CheckConstraint ของ `kind`) สร้างด้วย create_all
- `server/utils_io.py`: `checked_lesson_asset`, `lesson_asset_limit` และค่าคงที่ขนาด · `store_bytes` ลบ `.part` เมื่อเขียนไม่สำเร็จ · `/api/upload` และ `checked_upload_extension` ไม่เปลี่ยน (เทียบกับ `41f522e1`)
- endpoint (`server/routers/lesson_assets.py`): `POST /api/lessons/{id}/assets`, `POST /api/lessons/{id}/assets/link`, `GET /api/lessons/{id}/assets`, `GET /api/lesson-assets/{id}/file`, `DELETE /api/lesson-assets/{id}`
- กติกาที่เพิ่มจากสเปก:
  - ปฏิเสธนามสกุล `.pt/.pth/.pkl/.pickle/.ckpt` ทั้งชื่อไฟล์ที่อัปโหลดและชื่อใน zip เพราะ checkpoint ของ torch เป็น zip เอง ถ้าเช็กแค่ magic จะกลายเป็น dataset
  - ปฏิเสธ zip ว่าง, zip เสีย และชื่อแบบ `C:`
  - ชื่อไฟล์ตอนดาวน์โหลดลงท้ายด้วยนามสกุลที่ server เลือกจากเนื้อไฟล์
  - บันทึกลง DB ไม่สำเร็จ ให้ลบไฟล์ที่คำขอนั้นเพิ่งเขียน

**ผลตรวจ**
- `test_lesson_assets.py` 82, `test_storage.py` 23, `test_templates_api.py` 23, `test_courses_api.py` 55 รวมผ่าน 183/183
- `check.sh` CHECK PASS (BE ผ่าน 541 = 458 + 83, SURF ล้ม 15, node --test 12) · `npx tsc -b` ไม่มี error · `ui_checks.py` 19/19 (ข้าม A4e/A4f), `ui_checks_phase3.py` 23/23, `ui_checks_touch.py` 19/19
- uvicorn จริง :8000 บน `viper_course_tmp` (บัญชี 102, 104, 105 และผู้เยี่ยมชม ตรวจ `/api/auth/me` ก่อน) 15/15: ผู้สอนอัปโหลด PDF (3 MB ชื่อไทย), zip และใส่ลิงก์ · ผู้ลงทะเบียนเปิด PDF ได้และเนื้อไฟล์ตรง · ผู้ไม่ลงทะเบียนและผู้เยี่ยมชมได้ 404 · PDF เกิน 20 MB ได้ 413 · `.pt` ได้ 422 · `/static/backups...` และ `/static/private...` ได้ 404 · ไม่มี `.part` ค้าง
- Browser pane 1440 ธีมมืด (บัญชี 102 ที่ `http://[::1]:5173` เพื่อไม่แตะ session ของผู้ใช้ที่ `localhost`): เปลี่ยนปกผ่านหน้าต่างแก้ไข การ์ดแสดงปกใหม่ทันที `v` เปลี่ยน หน้าไม่ได้ reload และ console ไม่มี log (ใส่ไฟล์เข้า input ด้วย JavaScript เพราะ pane เลือกไฟล์ไม่ได้)
- ภาพ: `outputs/lesson-lab/T1__cover-before__teacher__1440__dark.png`, `T1__cover-after-no-reload__teacher__1440__dark.png` (ย่อเป็น 800×500 ตามขนาด pane)
- ปิด :8000 แล้ว · เพิ่มรายการชั่วคราวใน `.claude/launch.json` แล้วคืนเหมือนเดิม · `viper_db` ไม่มีตาราง `lesson_assets` และคอลัมน์ `cover_key` · ไม่มี `storage/` จริง

**ข้อจำกัดและสิ่งที่ยังไม่ได้ตรวจ**
- FastAPI รับ multipart ครบก่อนเรียก endpoint (ส่วนที่เกิน 1 MB ลงไฟล์ชั่วคราวบนดิสก์ ไม่ค้างในหน่วยความจำ) การจำกัดขนาดและการตรวจสิทธิ์จึงเกิดหลังรับ body แล้ว เหมือน `/api/upload` เดิม ถ้าจะกันตั้งแต่ต้นต้องจำกัดที่ reverse proxy หรือตรวจ `Content-Length`
- docx/pptx เป็น zip จึงรู้ชนิดหลังอ่านครบ ไฟล์ที่ขึ้นต้นด้วย zip ถูกอ่านได้ถึง 200 MB ก่อนจะตอบ 413 ที่เพดาน 20 MB
- ขนาดหลังแตก zip คิดจากค่าที่ zip ประกาศไว้ **ผู้ที่แตก zip (T7) ต้องหยุดที่ค่านั้นและตรวจเพดานซ้ำ** (มี comment `shortcut:` ในโค้ด)
- ไฟล์ภาพและ PDF เก็บตามไบต์เดิม ไม่ได้เข้ารหัสใหม่
- ยังไม่ได้ลองอัปโหลด dataset ขนาดใกล้ 200 MB, การอัปโหลดหรือลบพร้อมกันบน PostgreSQL และการเปิดไฟล์ในเบราว์เซอร์จริงแบบคลิกลิงก์ (UI อยู่ใน T2)
- ป้ายและหมวดของ `lesson_asset.create` / `lesson_asset.delete` ในหน้า audit log ยังไม่ได้เพิ่ม (อยู่ใน T13)
- `viper_course_tmp` มีคอร์ส "T1 files", Template "T1 cover check …" และ asset ทดสอบค้างอยู่ โดยไฟล์อยู่ในโฟลเดอร์ชั่วคราว


### [x] T2 UI: ไฟล์ของบท
- เกณฑ์รับ
  - [x] (จากผลตรวจ T1) กันคนที่ไม่มีสิทธิ์ส่งไฟล์ใหญ่มากินดิสก์: middleware ตอบ 413 ทันทีเมื่อ `Content-Length` ของ `POST /api/lessons/*/assets` เกิน 200 MB + ส่วนหัว multipart ก่อน FastAPI อ่าน body และมีเทสต์ (ไม่แก้ `/api/upload` เดิม)
  - [x] `learningApi.ts` เพิ่ม `listLessonAssets`, `uploadLessonAsset`, `addLessonLink` และ `deleteLessonAsset` (เพิ่ม stub ใน FAKE ของ `ui_checks_phase3.py`)
  - [x] ใน LessonEditor (`TeachPage.tsx`) เพิ่มส่วน "ไฟล์ของบท":
    - แยก "ไฟล์สำหรับ Lab" (ภาพ, dataset, model) และ "เอกสารอ่าน" (PDF, docx, pptx, ลิงก์)
    - มีปุ่มอัปโหลด ช่องใส่ลิงก์ และปุ่มลบ (confirm)
    - แสดงขนาดและชนิดไฟล์ ถ้าอัปโหลดไม่ผ่าน ให้ toast ข้อความไทย
  - [x] หน้า `/lessons/:id` สำหรับผู้ลงทะเบียนและผู้จัดการ แสดง "เอกสารประกอบ" เป็นลิงก์ดาวน์โหลดหรือเปิด PDF และลิงก์ภายนอกเปิดแท็บใหม่ด้วย `rel="noopener noreferrer"` ส่วนผู้ที่ยังล็อกอยู่ไม่เห็นรายการนี้
- ตรวจ:
  - ผู้สอนอัปโหลดภาพ, PDF และ zip แล้วใส่ลิงก์ ผู้เรียนที่ลงทะเบียนเปิด PDF ได้ ส่วนผู้เรียนที่ยกเลิกแล้วกดลิงก์เดิมได้ 404
  - ที่จอ 375 ไม่มี scroll แนวนอน
- ไฟล์: `src/lib/learningApi.ts`, `src/platform/types.ts`, `src/platform/pages/TeachPage.tsx`, `src/platform/pages/CoursesPage.tsx`, `scripts/ui_checks_phase3.py`
- ขึ้นกับ: T1 · ขนาด: M

#### ผลตรวจ T2 (29 พ.ย. 2569, branch `lesson-lab`, commit `d35e726e` และ `8cd6ed3a`)

**ต้นงาน: จำกัด Content-Length** (`d35e726e`)
- middleware `limit_lesson_upload` ตอบ 413 ให้ `POST /api/lessons/{id}/assets` ที่ประกาศเกิน 200 MB + 1 MB โดยไม่อ่าน body · วางไว้ชั้นในของ CORS เบราว์เซอร์จึงอ่าน 413 ได้ · `/api/upload` และ path อื่นไม่ถูกแตะ
- รูปแบบ path ใช้ `[^/]+` แทน "ตัวเลข" เพราะ route รับค่าอย่าง `+1` ได้ ถ้าจับเฉพาะตัวเลขจะเลี่ยงได้
- คำขอแบบ chunked (ไม่มี Content-Length) ยังผ่าน มีคอมเมนต์ว่า reverse proxy ต้องจำกัดอีกชั้น
- กับ server จริง: ส่งแค่ header ไป uvicorn ได้ 413 ทันที · ผ่าน vite proxy ได้ 413 เมื่อมี body ก้อนแรก (64 KB) เพราะ proxy ยังไม่ส่ง header ต่อจนกว่าจะมี body (เป็นเฉพาะ dev proxy)

**T2** (`8cd6ed3a`)
- `platform/LessonAssets.tsx` (ใหม่): `LessonAssetsSection` ใน LessonEditor และ `LessonDocuments` ในหน้าบทเรียน (mount เฉพาะเมื่อไม่ล็อก) · `types.ts`, `learningApi.ts` 4 ฟังก์ชัน และ stub 4 ตัวใน FAKE
- ที่เลือกเองเกินสเปก:
  - กลุ่ม "ไฟล์สำหรับ Lab" ฝั่งผู้อ่านแสดงชื่อและขนาดเท่านั้น ไม่มีลิงก์เปิดหรือดาวน์โหลด (ตีความจาก "อ่านอย่างเดียว") server ยังให้ผู้ลงทะเบียนเปิดไฟล์ได้
  - ปุ่ม "บันทึกบทเรียน" ปิดระหว่างอัปโหลด เพราะบันทึกแล้วหน้าต่างปิด ซึ่งจะยกเลิกคิวโดยไม่ถาม
  - ไฟล์ที่ล้มเหลวหลายไฟล์ในชุดเดียวรวมอยู่ใน toast เดียว เพราะ toast แสดงได้ทีละข้อความ
  - ช่องลิงก์ไม่ใช้ `<form>` ซ้อน กด Enter คือเพิ่มลิงก์ ไม่ใช่บันทึกบทเรียน
  - URL ของลิงก์แสดงไม่เกิน 2 บรรทัด (ดูเต็มได้จาก tooltip หรือเปิดลิงก์)
- ปิดหน้าต่างระหว่างอัปโหลด: ไฟล์ที่กำลังส่งอยู่ยังส่งจนจบ ไฟล์ที่ยังไม่ส่งถูกยกเลิก

**ผลตรวจ**
- `test_lesson_assets.py` 95/95 (82 เดิม + 13) · `check.sh` CHECK PASS (BE ผ่าน 554 = 541 + 13, SURF ล้ม 15, node --test 12) · `npx tsc -b` ไม่มี error · `ui_checks.py` 19/19 (ข้าม A4e/A4f), `ui_checks_phase3.py` 23/23, `ui_checks_touch.py` 19/19
- เบราว์เซอร์ 48/48: Playwright + uvicorn จริง :8000 (`current_database()` = `viper_course_tmp`) + vite ที่ `http://[::1]:5173` บัญชี 102, 104, 105 และผู้เยี่ยมชม ตรวจ `/api/auth/me` ทุกครั้ง
  - a–d: อัปโหลด 4 ไฟล์พร้อมกัน สถานะ 1/4 ถึง 4/4 และเข้ากลุ่มถูก · `.png` ปลอมได้ toast ไทยและไฟล์ถัดไปยังอัปโหลด · ไฟล์เกิน 20 MB ถูกกันก่อนส่ง · `javascript:` ไม่มีคำขอ · ยกเลิก/ยืนยันการลบถูกต้อง
  - ระหว่างอัปโหลด (ชะลอ network): ปิดต้อง confirm และไฟล์ที่ยังไม่ส่งไม่ถูกส่ง
  - e: PDF เปิดแท็บใหม่ 200 `application/pdf` inline · docx ดาวน์โหลด (`attachment`) เนื้อไฟล์ตรง หน้าไม่เปลี่ยน · บทไม่มีไฟล์ไม่แสดง section · ยกเลิกลงทะเบียนแล้วลิงก์เดิมได้ 404
  - f, g: หน้าล็อกและผู้เยี่ยมชมไม่มีคำขอ `/assets`
  - h: 1440 และ 375 มืด/สว่าง ทั้ง editor (5 รายการ) และหน้าบทเรียน: ที่ 375 `scrollWidth` 375, modal 16–359, ปุ่มไม่ซ้อนชื่อ · console ไม่มี error นอกจากที่ตั้งใจ
- ภาพ 18 ภาพ: `outputs/lesson-lab/T2__*`
- ปิด :8000 แล้ว ไม่ได้แก้ไฟล์ชั่วคราวใน repo · `ui.tsx` ไม่เปลี่ยน · `LESSON_LAB_LATER` ยังอยู่

**ยังไม่ได้ตรวจ**
- Safari, Firefox และมือถือจริง · การเปิด PDF ตรวจจาก status และ header ใน Chromium แบบ headless ไม่ได้ดูตัวแสดง PDF
- อัปโหลด zip ใกล้ 200 MB จากหน้าเว็บ และข้อความเมื่อ server ตอบ 413 กลางการส่งในเบราว์เซอร์ (ถ้า proxy ตัดการเชื่อมต่อก่อน หน้าเว็บจะแสดง "บันทึกไม่สำเร็จ ลองใหม่อีกครั้ง") ปกติหน้าเว็บกันขนาดเกินก่อนส่งแล้ว
- ไฟล์ที่ `source=answer_run` (ป้าย "จากเฉลย") ยังไม่มีทางสร้างจนกว่าจะถึง T8
- toast ใช้ไอคอนเครื่องหมายถูกแม้เป็นข้อความผิดพลาด (คำถามเปิดเดิมใน plan)
- `viper_course_tmp` มีคอร์ส "T2 ไฟล์ของบท" หลายชุดจากการรันตรวจ โดยไฟล์อยู่ในโฟลเดอร์ชั่วคราว


### จุดตรวจ 1
- [x] `CHECK PASS`, tsc และสคริปต์ UI ผ่าน
- [x] ทดสอบผ่าน uvicorn และ vite จริงบนฐานชั่วคราวอย่างน้อย 1 รอบ
- [x] **ให้ผู้ใช้ดูภาพไฟล์ของบทก่อนเริ่ม T3** (ผู้ใช้ให้ผ่าน 30 พ.ย. 2569)

## ระยะ 2: Activity และ Lab ของบท

### [x] T3 ★ Backend: activity และเฉลย
- เกณฑ์รับ
  - [x] model `LessonActivity` ตาม plan (unique lesson_id, version และ reference_status)
  - [x] `PUT /api/lessons/{id}/activity` (ผู้จัดการ):
    - สร้างหรือแก้ได้: โจทย์, คำใบ้, node_states, allowed_node_types, น้ำหนัก, ช่วงคลาดเคลื่อน, ช่วงคะแนน, max_score และ timeout_minutes
    - ตรวจค่าทุก field: node_states ต้องอ้าง id ที่มีในเฉลย, allowed_node_types ต้องเป็นชนิดใน catalog ของกลุ่มที่เปิดอยู่, ช่วงคะแนนเรียงและไม่ซ้ำ, timeout 1–30 หรือ null
  - [x] `POST /api/lessons/{id}/activity/answer` รับ `{template_id}`:
    - Template ต้องเป็นของผู้สอนนั้นและเป็น Private ส่วน admin ใช้ของใครก็ได้
    - คัดลอก workflow โดยตัด `payload` ทุกโหนดออก และตั้งค่าเริ่มต้นให้ทุกโหนดเป็น `hidden`
    - ถ้ามี activity อยู่แล้ว version +1 และ reference_status เป็น `pending`
    - audit `activity.answer_update`
  - [x] `DELETE /api/lessons/{id}/activity` (soft delete) ตอบพร้อมจำนวนงานที่ส่งแล้ว (ใช้กับกล่องยืนยันของ Q32)
  - [x] `GET /api/lessons/{id}/activity`:
    - ผู้จัดการได้ทุก field ยกเว้น reference_results ดิบ
    - ผู้ลงทะเบียนได้เฉพาะ: โจทย์, จำนวนคำใบ้ (ไม่ส่งเนื้อหาคำใบ้), allowed_node_types, workflow เริ่มต้น (เฉพาะโหนด `locked`/`editable` และเส้นเชื่อมที่ทั้งสองฝั่งแสดง), เพดาน epoch, max_score และช่วงคะแนน
    - **ห้ามส่ง** id, ชนิด หรือพารามิเตอร์ของโหนดที่ซ่อน
  - [x] `POST /api/lessons/{id}/activity/hints/next` (ผู้ลงทะเบียน) คืนคำใบ้ข้อถัดไป *(T3: client ส่ง `opened` มาเอง ยังไม่เก็บบน server การเก็บใน draft ย้ายไป T5)*
  - [x] Lesson response มี `activity` สรุปสั้น (มีหรือไม่มี, version และสถานะเฉลย) แทน null
  - [x] เทสต์:
    - ผู้สอนคนอื่นใช้ Template ของตัวเองกับบทของอีกคนไม่ได้
    - ใช้ Template แบบ Public เป็นเฉลยไม่ได้
    - ลบ Template ต้นทางแล้วเฉลยยังอยู่ครบ
    - JSON ของผู้ลงทะเบียนไม่มี id หรือชนิดของโหนดที่ซ่อน (ตรวจทั้ง string ของ response)
    - คำใบ้เปิดทีละข้อ และเปิดเกินจำนวนไม่ error
    - อัปเดตเฉลยแล้ว version ขึ้น
- ไฟล์: `server/models.py`, `server/schemas.py`, `server/routers/lesson_activities.py` (ใหม่), `server/main.py`, `tests/test_lesson_activities.py`
- ขึ้นกับ: T2 · ขนาด: M

#### ผลตรวจ T3 (30 พ.ย. 2569, branch `lesson-lab`, commit `89028d62` และ `dd661453`)

**ต้นงาน** (`89028d62`): แถวไฟล์ฝั่งผู้สอนใช้ `ReaderLink` (เปิด / ดาวน์โหลด / เปิดลิงก์) ปุ่มลบคงเดิม

**T3** (`dd661453`)
- `server/node_catalog.py` (22 ชนิดของกลุ่มที่เปิดอยู่) และเทสต์ที่อ่าน `nodeCatalog.ts`
- ตาราง `lesson_activities` และ router `server/routers/lesson_activities.py`:
  `GET`, `PUT`, `DELETE /api/lessons/{id}/activity`, `POST .../activity/answer`, `POST .../activity/hints/next`
- Lesson response มี `activity: {exists, version, reference_status}` เฉพาะผู้ที่อ่านเนื้อหาบทได้ (ผู้ที่ไม่มีสิทธิ์ได้ null) · ฝั่งเว็บเก็บใน field ใหม่ `activitySummary` (optional) ส่วน `activity` เดิมยังเป็น null เพราะ `CoursesPage` ใช้ `activity.title` วาดกล่อง Guided Lab

**การคัดลอกเฉลย (ผู้ใช้ตัดสิน 30 พ.ย.)**
- เก็บตามรายชื่อ key: `params` ทุกชนิด และข้อมูลตั้งต้น `image-input` (name, url, path, width, height), `multi-image-input` (dataset_images), `yolo-dataset` (annotations_by_image, class_names), `classification-evaluation` (evaluation_input_mode, evaluation_input, evaluation_input_name) · ใน `data` เก็บแค่ `label` กับ `payload` · พารามิเตอร์อยู่ที่ `payload.params` (ถ้ามีแต่ `data.params` ให้ย้ายเข้า)
- field `input_refs` `[{node_id, key, url}]` (เฉพาะมุมมองผู้จัดการ) ไฟล์ y_true/y_pred ฝังอยู่ใน workflow จึงมี `url: null`
- `params.model_path` และ `params.dataset_yaml` อ้างไฟล์ได้เหมือนกัน แต่ **ไม่ได้อยู่ใน `input_refs`** (นอกรายการที่ผู้ใช้ระบุ)

**ที่ต่างจากหรือเพิ่มจากสเปก**
- `lesson_id` ไม่ซ้ำเฉพาะแถวที่ยังไม่ถูกลบ (partial unique index แบบ `courses.code`) แถวที่ soft delete จึงเก็บไว้ให้ถังขยะ (T12) และสร้างใหม่ได้ · **T9:** activity ที่สร้างใหม่เริ่ม version 1 อีกครั้ง submission ต้องอ้าง `activity_id` ด้วย ไม่ใช่แค่ `lesson_id` + version
- อัปเดตเฉลยจะคง `node_states` และ `tolerances` เมื่อ **id และชนิด** ตรงกัน เพราะ id ใน Official Template เป็นค่าคงที่ ถ้าคงตาม id อย่างเดียว สถานะ `locked` อาจไปเปิดโหนดอื่นให้ผู้เรียนเห็น
- `PUT` ที่ส่ง `node_states` คือค่าทั้งชุด โหนดที่ไม่ได้ส่งกลับเป็น `hidden`
- `starter_workflow` ตั้ง id เส้นเชื่อมใหม่ เพราะ id เดิมอาจมีชื่อโหนดที่ซ่อนอยู่
- `max_score` ต่ำกว่า 10 โดยไม่ตั้ง `score_bands` ได้ 422 เพราะช่วงเริ่มต้นให้ถึง 10 คะแนน
- `yolo-train` ที่ไม่มี `epochs` ใช้ค่า default ของ server (10) เพดานคือ 12

**ผลตรวจ**
- `test_lesson_activities.py` 110, `test_node_catalog.py` 3, `test_courses_api.py` 55 รวมผ่าน 168/168 · ใส่บั๊กในหน่วยความจำ 6 แบบ (ส่งโหนดซ่อน, ส่งเส้นทั้งหมด, ใช้ id เส้นเดิม, แนบ input ของโหนดซ่อน, คงสถานะตาม id อย่างเดียว, รายชื่อชนิดคลาดกัน) เทสต์ล้มทุกแบบ
- `check.sh` CHECK PASS (BE ผ่าน 667 = 554 + 113, SURF ล้ม 15, node --test 12) · `npx tsc -b` ไม่มี error · `ui_checks.py` 19/19 (ข้าม A4e/A4f), `ui_checks_phase3.py` 23/23, `ui_checks_touch.py` 19/19
- uvicorn จริง :8000 บน `viper_course_tmp` (บัญชี 102, 104, 105 ตรวจ `/api/auth/me`) 16/16: ผู้สอน A เปิด Official "Homography Estimation" ใน Lab กด Start แล้วบันทึกเป็น Private ผ่าน UI → ตั้งเป็นเฉลย → ล็อก 2 โหนดและเลือกคลัง → ผู้เรียนได้ 2 โหนด ไม่มี id, label หรือพารามิเตอร์ของ 4 โหนดที่ซ่อน
  - workflow หลังรันจริง (27 key ใน payload, 1,235,104 ตัวอักษร) คัดลอกแล้วเหลือ 1,805 ตัวอักษร ไม่มีผลรันเหลือ
- ภาพ: `outputs/lesson-lab/T3__a-teacher-links__1440__dark.png`
- การรันใน Lab ระหว่างตรวจสร้างไฟล์ผลตามปกติใต้ `outputs/features/` · ปิด :8000 แล้ว · ไม่ได้แก้ Template ต้นทาง และไม่ได้แตะ `viper_db`

**ที่อยู่ของไฟล์ input**
- รอบตรวจ (workflow หลังรันจาก Official Homography): `n1-ref` → `outputs/samples/1.png`, `n2-target` → `outputs/samples/2.png`
- Official Template ที่เปิดอยู่ทั้ง 9 ตัว: ไฟล์ input ทุกไฟล์อยู่ใต้ `outputs/samples/` หรือ `outputs/samples/shapes-yolo/` อยู่ใน git และมีไฟล์ครบ (Shapes End-to-End 10 รายการ)

**⚠️ พบระหว่างตรวจ ต้องตัดสินใจก่อน T4/T6/T8**
- ปุ่ม "บันทึก Template" ของ Lab (`sanitizeWorkflowDocument`, `lib/templateApi.ts:175` มีมาก่อนแผนนี้) **เก็บ `payload` แค่ `params`** ภาพ input, `dataset_images`, `annotations_by_image`, `class_names` และไฟล์ y_true/y_pred จึงไม่อยู่ใน Template ที่ผู้สอนบันทึกจาก Lab
- ผลคือเฉลยที่ตั้งจาก Template แบบนี้มี `input_refs` ว่าง โหนด `image-input` ใน `starter_workflow` ไม่มีภาพ และ T8 จะรันเฉลยไม่ได้
- ยังไม่ได้แก้ (นอกขอบเขต T3)

**ยังไม่ได้ตรวจ**
- การแก้ activity พร้อมกันบน PostgreSQL · เฉลยจาก Template ของ YOLO ผ่าน uvicorn (มีเทสต์ระดับ API เท่านั้น)
- ป้ายและหมวด audit ของ `activity.*` (T13)


### [x] T3b ★ Template เฉลยของบทและโหมดเฉลยใน Lab (plan ข้อ 29–37)
- เกณฑ์รับ
  - [x] Template มีคอลัมน์ใหม่ `lesson_id` (nullable, FK lessons SET NULL) และ `kind` (`regular|lesson_answer` ค่าเริ่มต้น regular) เพิ่มด้วย ALTER แบบ `_ensure_template_columns` แล้วสร้าง unique index สำหรับ (lesson_id) ที่ kind=lesson_answer และ deleted_at IS NULL
  - [x] endpoint ของผู้จัดการคอร์ส:
    - `GET /api/lessons/{id}/answer-template`: คืน Template เฉลยของบท (workflow เต็ม) ถ้าไม่มีหรือถูกลบ ให้สร้างจากสำเนาเฉลยที่ใช้อยู่ (ถ้ามี) หรือคืน 404
    - `PUT /api/lessons/{id}/answer-template` รับ workflow เต็ม:
      - server ตัดผลรัน, status และ job id ออกด้วยรายชื่อ key ชุดเดียวกับ T3
      - ทุก url/path ของ input ต้องชี้ไฟล์ของบทนั้นเท่านั้น (`/api/lesson-assets/{id}/file` หรือ key ของ asset) ไม่งั้นตอบ 422
      - สร้างหรือทับ Template เฉลย (owner = ผู้เรียกใช้ visibility = private) แล้ว audit `answer_template.save`
  - [x] Template ชนิด lesson_answer:
    - เปลี่ยน visibility หรือตั้งเป็น Official ไม่ได้ (ทุกทาง รวม admin ตอบ 422)
    - ไม่อยู่ใน `/api/templates` สาธารณะ, `/official` และคลัง Template ของ Lab
    - `/api/templates/mine` ส่ง `kind` และ `lesson` สรุป {course_title, lesson_title, lesson_id, course_id, deleted}
  - [x] T3 `POST /activity/answer` รับเฉพาะ Template เฉลยของบทนั้น (Template ปกติได้ 422) และเทสต์เดิมที่ใช้ Template แบบ Private ปกติให้แก้ค่าที่คาด ห้ามลบเทสต์
  - [x] ไฟล์ของบทเป็น input ของ handler ได้: ฟังก์ชันใหม่ฝั่ง server แปลง `/api/lesson-assets/{id}/file` เป็น path จาก `materialize` หลังตรวจสิทธิ์ผู้เรียก (ผู้จัดการ หรือผู้ลงทะเบียน active) แล้วใช้ใน `resolve_image_path` หรือ wrapper ของ route ประมวลผลที่โหนด input ใช้ ห้ามเปิดให้คนอื่นใช้ path ใน `outputs/private/`
  - [x] **โหมด Lab ของบท** (ใช้ซ้ำใน T6):
    - `labBridge` เปิด `/lab` พร้อม context `{mode: 'answer' | 'lesson', lessonId}` เป็นแท็บแยก ชื่อ "เฉลย: {ชื่อบท}"
    - โหนด input เลือกได้จากไฟล์ของบท (รายการจาก `listLessonAssets`) และปุ่มอัปโหลดในโหมดนี้เรียก `uploadLessonAsset` แทน `/api/upload`
    - ปุ่ม "เก็บ Template" ถูกแทนด้วย "เก็บเฉลย" ที่เรียก PUT ข้างบน แล้วถาม "ใช้เป็นเฉลยของบทนี้เลยไหม?" (ถ้ามีงานที่ส่งแล้ว ให้บอกเรื่อง version)
    - Lab อิสระเหมือนเดิมทุกอย่าง
  - [x] หน้า Template ของฉัน: แสดงป้าย "เฉลย · {คอร์ส} / {บท}" (ลิงก์ไปหน้าออกแบบ) หรือ "เฉลย · บทถูกลบแล้ว" ซ่อนตัวเลือก visibility และ "เปิดใน Lab" เปิดโหมดเฉลย
  - [x] เทสต์ (ฝั่ง server, T3b-1): Template เฉลยเก็บภาพ input และกรอบ annotation ครบ แต่ไม่เก็บผลรัน, input ที่ชี้ `/static/uploads/...` หรือไฟล์ของบทอื่นได้ 422, เปลี่ยน visibility ของ Template เฉลยได้ 422 ทุกทาง, Template เฉลยไม่อยู่ในรายการสาธารณะ, ผู้สอนคนอื่นเปิดไม่ได้ (403 ของคอร์สเผยแพร่แล้ว ไม่ใช่ 404 — ดูผลตรวจ T3b-2), 1 บทมีได้ตัวเดียว, ลบแล้วเปิดใหม่ได้ Template จากสำเนาเฉลย, ผู้เรียนที่ไม่ได้ลงทะเบียนใช้ไฟล์ของบทเป็น input ของ handler ไม่ได้, Lab อิสระยังบันทึก Template ปกติแบบเดิม (payload มีแค่ params)
  - [x] ~~เทสต์ฝั่ง UI (`tests/`, pytest+Playwright หรือเทียบเท่า)~~ ไม่ทำ (ผู้ใช้ตัดสิน 15 ธ.ค. 2569): ครอบด้วย ui_checks_phase3 และการตรวจในเบราว์เซอร์จริงแล้ว ·: T3b-2 นี้ตรวจผ่าน `scripts/ui_checks_phase3.py` (mock API) และเบราว์เซอร์จริงเท่านั้น ยังไม่มีเทสต์ไฟล์ถาวรแยกสำหรับ T3b-2 เอง
- ตรวจ (uvicorn + เบราว์เซอร์บน viper_course_tmp):
  - ผู้สอนเปิด "สร้างเฉลยใน Lab" → อัปโหลดภาพ 2 ไฟล์ในโหนด input → ต่อ SIFT → FLANN → Homography → รัน → เก็บเฉลย → ตอบ "ใช้เลย"
  - activity มี `input_refs` 2 ไฟล์ที่เป็นไฟล์ของบท และภาพทั้งสองขึ้นใน "ไฟล์สำหรับ Lab" ของบท
  - Template เฉลยมีป้ายในรายการ Private
- ไฟล์: `server/models.py`, `server/main.py`, `server/routers/templates.py`, `server/routers/lesson_activities.py`, `server/utils_io.py`, `src/platform/labBridge.ts`, `src/pages/LabPage.tsx` (เฉพาะการแยกโหมด), โหนด input, `src/platform/pages/TemplatesPage.tsx`, เทสต์
- ขึ้นกับ: T3 · ขนาด: XL → แยกเป็น T3b-1 backend (เสร็จแล้ว) และ T3b-2 UI (โหมด Lab ของบท + ป้าย, เสร็จแล้ว, ผลตรวจด้านล่าง)

#### ผลตรวจ T3b-1 (30 พ.ย. 2569, branch `lesson-lab`, commit `a0c7171b`, `bc87bdb9`, `3fbc9743` และ commit หลังนี้)

**ก่อนเริ่ม: ช่องโหว่ `dataset_yaml`** (`a0c7171b`, นอกขอบเขตเดิมของ T3b-1 แต่พบระหว่างอ่าน handler ก่อนแก้ไฟล์ของบทเป็น input) — `/api/detection/train`, `/train/start` และ `/api/evaluation/detection` อ่าน `dataset_yaml` โดยไม่ผ่าน `resolve_image_path` จึงรับ path ใดก็ได้บนเครื่องและข้อความ error มีเนื้อไฟล์/path เต็มหลุดออกมา มีมาตั้งแต่ก่อนแผนนี้ (commit `84537cb9` 31 ก.ค. และ `86e748df` 31 ส.ค. 2569) แก้ด้วย `utils_io.require_dataset_yaml` (ไฟล์เองและทุก path ข้างในต้องอยู่ใต้ `outputs/`) เรียกที่ทั้งสาม router ข้อความ error เป็น "Dataset YAML ใช้ไม่ได้" เสมอ รายละเอียดลง log เท่านั้น บันทึกไว้ในหัวข้อความปลอดภัยของ `tasks/plan.md` ให้ตรวจ log ย้อนหลังได้

**ผล `check.sh` ของ WIP `bc87bdb9` ก่อนแก้:** CHECK FAIL — pytest ล้มเพิ่ม 2 รายการนอกชุดเดิม (`test_schema_columns.py::test_alter_sql_types_match_the_postgresql_ddl_of_the_models` และ `test_deleted_at_is_added_to_a_table_that_already_has_the_official_columns`) เพราะคอลัมน์ใหม่ `kind VARCHAR(20) DEFAULT 'regular'` (มีเครื่องหมายคำพูด) และ `lesson_id INTEGER REFERENCES ...` ทำให้ regex ของเทสต์ตัวช่วย (ที่เทียบ SQL ของ ALTER กับชนิดคอลัมน์ของโมเดล) จับไม่ครบ แก้โดยขยาย regex ให้รู้จัก `DEFAULT '...'` และ `REFERENCES ...` (commit `3fbc9743`)

**T3b-1 (commit หลัง `3fbc9743`)**
- **วิธีที่ใช้แทน ContextVar:** ยืนยันด้วยการทดลองจริง (dependency แบบ sync ตั้งค่า แล้ว handler แบบ sync อ่านค่าเดิมไม่ได้ แม้รันในเธรดเดียวกัน เพราะ Starlette รันแต่ละ sync call ผ่าน `contextvars.copy_context()` คนละชุด) จึงเปลี่ยนมาใช้:
  1. `require_lesson_asset_access` เป็น **async def** dependency (รันบน event loop ตรง ไม่ผ่าน threadpool) อ่าน `await request.body()` เฉพาะ `Content-Type: application/json`, เดินทุก string ในโครงสร้างแบบ recursive, ตรวจแต่ละ reference ด้วย DB แล้ว **raise 404/413 เองก่อนที่ handler จะเริ่ม** — ไม่ส่งค่าอะไรให้ handler ทางอ้อมเลย
  2. `utils_io.resolve_image_path`/`locate_file` รู้จัก `/api/lesson-assets/{id}/file` แล้วเรียก `materialize(key)` โดย id→key มาจาก callback `set_lesson_asset_lookup` (ตั้งใน `main.py`) ไม่ import models เข้า utils_io ไม่ตรวจสิทธิ์ซ้ำ (เชื่อว่า dependency ข้อ 1 ตรวจแล้ว)
  - ยืนยันด้วยเทสต์จริงผ่าน TestClient ทั้งฝั่งอนุญาตและฝั่งปฏิเสธ (`tests/test_answer_templates.py`) และยืนยันว่า handler ยังอ่าน body ของตัวเองได้ปกติหลัง dependency อ่านไปแล้ว (Starlette cache `request._body`)
- **helper สิทธิ์:** ดึง `can_read_asset(db, asset, user) -> bool` ออกจากของเดิมใน `lesson_assets.py` (T1) ใช้ร่วมกันทั้ง `GET .../file` และ dependency ใหม่ ไม่มีกติกาสิทธิ์ชุดที่สอง
- **กันเดา path cache:** `_private_cache_key` normalize แบบเดียวกับ `hide_private_cache` (`posixpath.normpath` + `casefold`) รับทั้ง `/static/private/...` และ path จริงใต้ `PRIVATE_CACHE_DIR` แล้วแปลงกลับเป็น `storage_key` ไปตรวจสิทธิ์เหมือน asset id — ปฏิเสธ `..`, `//` และตัวพิมพ์ต่าง
- **จำกัดขนาด body:** เกิน 2 MB ตอบ 413 ก่อนอ่าน (เช็ก `Content-Length` ก่อน แล้วเช็กขนาดจริงอีกรอบกันกรณีไม่มี header)
- **เพิ่มจากสเปก:** พบว่า `viper_course_tmp` มีตาราง `lesson_activities` เก่าจากการตรวจ T3 ค้างอยู่ (ไม่มีคอลัมน์ `answer_copied_at` ที่เพิ่มใน `bc87bdb9`) — เพิ่ม `_ensure_lesson_activity_columns` (ALTER แบบเดียวกับ `_ensure_template_columns`) เพราะคอลัมน์ใหม่บนตารางที่มีอยู่แล้วไม่ได้มาเองจาก `create_all` พร้อมเทสต์ 2 ตัวใน `test_schema_columns.py`

**ผลตรวจ**
- `test_answer_templates.py` 36, `test_lesson_activities.py` 140, `test_templates_api.py` 23, `test_lesson_assets.py` 95 รวมผ่าน 723/723 (ของทั้งโครงการ นับจาก `check.sh`) · `check.sh` CHECK PASS (BE ผ่าน 723 = 686 + 37 นับจากก่อนแก้ WIP, SURF ล้ม 15, node --test 12) · `npx tsc -b` ไม่มี error · `ui_checks.py` 19/19 (ข้าม A4e/A4f), `ui_checks_phase3.py` 23/23, `ui_checks_touch.py` 19/19
- **ยืนยันว่าเทสต์จับได้จริง:** ปิด `require_lesson_asset_access` ในหน่วยความจำ (ไม่มีผล เพราะ `Depends()` จับ reference ฟังก์ชันไว้ตั้งแต่ตอน import) แล้วเปลี่ยนมาบังคับ `can_read_asset` ให้คืน `True` เสมอแทน — เทสต์ 5 ตัวที่ตรวจการปฏิเสธล้มพอดี (ตัวอื่นผ่านเหมือนเดิม) ยืนยันว่า dependency ทำงานจริงไม่ใช่ผ่านเฉยๆ
- uvicorn จริง :8000 บน `viper_course_tmp` (บัญชี 102, 104, 105 ตรวจ `/api/auth/me`) **8/8**: อัปโหลดภาพของบท 2 ไฟล์ → `PUT answer-template` (image-input ×2 → sift ×2 → flann → homography) → เรียก sift, flann, homography ต่อกันด้วยไฟล์ของบทได้ผลจริง (9 inliers / 13 good matches) → `POST /activity/answer` ได้ `input_refs` 2 ไฟล์ → ผู้เรียนที่ไม่ได้ลงทะเบียนเรียก sift ไฟล์เดียวกันได้ 404 → Lab อิสระยังรัน sift ด้วย `/static/samples/...` ได้เหมือนเดิม
  - ระหว่างตรวจเจอ backend จริงของผู้ใช้เอง (`--reload`, ต่อ `viper_db`) เปิดอยู่ที่ :8000 (ผู้ใช้เริ่มเอง ไม่ใช่ของงานนี้) `--reload` หยิบโค้ดที่แก้ไปรันกับ `viper_db` จริง ทำให้ `viper_db` มีคอลัมน์ `templates.kind`, `templates.lesson_id` และ `lesson_activities.answer_copied_at` แล้ว (ผู้ใช้ยืนยันแล้วว่าเป็นของเขาเอง ไม่ต้องแก้หรือย้อน) **จึงไม่เป็นจริงที่ `viper_db` ไม่มีคอลัมน์ใหม่ตามเกณฑ์เดิม** แต่เกิดจาก backend ของผู้ใช้เอง ไม่ใช่จากสคริปต์หรือคำสั่งใดที่รันในงานนี้
- `.claude/launch.json` ไม่ถูกแก้ และไม่ได้รันสคริปต์ใดกับ `viper_db` โดยตรง

**ยังไม่ได้ตรวจ (T3b-1)**
- การแก้ไฟล์ของบทเป็น input พร้อมกันหลายคำขอ (race) และกับ PostgreSQL จริงนอกเหนือจากที่ทดสอบผ่าน uvicorn ด้านบน

#### ผลตรวจ T3b-2 (30 พ.ย. 2569, branch `lesson-lab`, ต่อจาก T3b-1)

**UI ที่ทำ**
- `src/types.ts`: `WorkflowTab.lessonContext?: LessonLabContext` ({mode, lessonId, lessonTitle, courseId}) เก็บลง localStorage ไปกับแท็บเดิม ไม่มีโค้ดอื่นต้องแก้
- `src/platform/lessonLabContext.tsx` (ใหม่): React context ที่ `LabPage` ครอบ `FlowCanvas` ด้วยค่าของแท็บที่ active อยู่ (`null` นอกโหมดเฉลย)
- `src/platform/labBridge.ts`: เพิ่ม `pushAnswer`/`takeAnswer`/`peekAnswer` (ชุดที่สอง คนละ state กับ `push`/`take`/`peek` เดิมของ Templates หน้าเดิม ใช้ `listeners`/`emit` ร่วมกัน) ส่ง `{template: {name, workflow} | null, lessonContext}`
- `src/lib/learningApi.ts`: เพิ่ม `getAnswerTemplate` (404→null), `saveAnswerTemplate` (422 ที่มี `invalid_refs` throw `InvalidAnswerRefsError`), `useAsLessonAnswer`; ทุกตัว 403/404 throw `AnswerAccessError` ข้อความ "คุณไม่มีสิทธิ์แก้เฉลยของบทนี้แล้ว"
- `src/lib/templateApi.ts`: เพิ่ม `kind`/`lesson` (`TemplateLessonSummary`) ใน `TemplateSummary`
- `src/pages/LabPage.tsx`: `openAnswerTab` (สลับไปแท็บเดิมถ้ามี ไม่มีเปิดแท็บเปล่า) toolbar สลับ "เก็บ Template" ↔ "เก็บเฉลย" ตาม `activeLessonContext`, `handleSaveAnswer` ส่ง snapshot เต็มไม่ผ่าน `sanitizeWorkflowDocument`, 422 (`invalid_refs`) ตั้งโหนดเป็น `fault` ผ่าน `FlowCanvasHandle.setNodeFaults` (เมธอดใหม่ที่เพิ่มใน `FlowCanvas.tsx`) และแสดงข้อความรวมที่แถบ `labNotice` เดิม (**ไม่ใช่** `useToast()` — พบว่า `/lab` อยู่นอก `platform/Layout.tsx` ที่ห่อ `ToastContext.Provider` เรียก `notify()` แล้วเงียบ แก้แล้วใช้ `labNotice` แทน)
- `src/platform/AnswerConfirmDialog.tsx` (ใหม่): Modal "ใช้เป็นเฉลยของบทนี้เลยไหม?" บอก version N+1 เมื่อมีสำเนาเดิมอยู่
- `src/platform/pages/TeachPage.tsx`: ปุ่ม icon "เฉลยใน Lab" (aria-label `เฉลยใน Lab ของ {ชื่อบท}`) ทุกแถวบท
- `src/platform/useOpenInLab.ts`: `kind === 'lesson_answer'` และบทยังไม่ถูกลบ → GET answer-template แล้วเปิดโหมดเฉลยแทน `loadPlatformTemplate`
- `src/platform/pages/TemplatesPage.tsx`, `TemplateDetail.tsx`, `ProfilePage.tsx`: ป้าย "เฉลย · {คอร์ส}/{บท}" หรือ "เฉลย · บทถูกลบแล้ว" ในแท็บ "ของฉัน", ปุ่ม "เปิดใน Lab" ปิด+title "บทถูกลบแล้ว" เมื่อบทถูกลบ (ทั้ง 3 จุดที่มีปุ่มนี้)
- `src/platform/templateAccess.ts`: `canManageTemplate` ให้ admin แก้ไอคอนดินสอของเฉลยได้ด้วย (Private ปกติของคนอื่นยังแก้ไม่ได้เหมือนเดิม)
- `src/components/nodes/ImageInputNode.tsx`, `MultiImageInputNode.tsx`: ปุ่ม "เลือกไฟล์ของบท" (popover จาก `listLessonAssets` กรอง `contentType` ขึ้นต้น `image/`) ในโหมดเฉลยเท่านั้น และอัปโหลดในโหมดนี้เรียก `uploadLessonAsset` แทน `uploadImages` — `payload.url`/`path`/`result.image` เป็น `fileUrl` ตรงๆ ไม่มี host เสมอ (ยืนยันด้วย JS ในเบราว์เซอร์จริง) ส่วนการแสดงผล (`<img>`) ยังผ่าน `abs()`
- `src/FlowCanvas.tsx`: เพิ่มเมธอด `setNodeFaults` บน `FlowCanvasHandle` (ตั้งเฉพาะ status/description ไม่กระทบ viewport)
- **ตัดออก**: `yolo-dataset` (`annotations_by_image`) ไม่ได้ทำให้ใช้ไฟล์ของบทได้ในรอบนี้ — ไม่ใช่โหนดในสเปกทดสอบ (image-input×2→sift×2→flann→homography) และโครงสร้างคีย์ต่างจาก image/multi-image input พอที่จะต้องออกแบบแยก ไม่ได้แก้ไฟล์ของ node นี้เลย

**บั๊กที่พบระหว่างตรวจเบราว์เซอร์จริงและแก้แล้ว (อยู่ในไฟล์ T3b-2 เอง ไม่ใช่ server)**
1. `useToast()` ใน `LabPage.tsx` คืนค่า no-op เพราะ `/lab` ไม่ได้อยู่ใต้ `platform/Layout.tsx` — ข้อความ error (422/403/404/ไม่มีโหนด) ไม่เคยแสดงเลย แก้เป็น `labNotice` (แถบข้อความเดิมที่ LabPage ใช้อยู่แล้ว) ยืนยันด้วยภาพหน้าจอเห็นข้อความ "ไฟล์ input ต้องเป็นไฟล์ของบทนี้เท่านั้น" ที่แถบล่างจริง
2. `openAnswerTab` ของ Template เฉลยเก่าที่เคยบันทึกไว้ตอน T3b-1 (สคริปต์ตรวจ uvicorn ของรอบก่อน) ไม่มี `position` ต่อโหนด (รูปแบบ workflow ที่ไม่ผ่าน canvas จริงจึงไม่มี position) ทำให้ React Flow ล่มทั้งหน้า (`Cannot read properties of undefined (reading 'x')`) — เป็นข้อมูลทดสอบเก่าที่หลงเหลือใน `viper_course_tmp`, ไม่ใช่สิ่งที่ "เก็บเฉลย" จริงจะสร้างได้ (snapshot จาก canvas มี position เสมอ) แต่ใส่ fallback เรียงเป็นตารางกัน crash ไว้กันข้อมูลแปลกแบบนี้ในอนาคตด้วย

**ผลตรวจอัตโนมัติ**
- `npx tsc -b` ไม่มี error · `scripts/check.sh` = CHECK PASS (BE 730, SURF ล้ม 15, node --test 12, FE lint/build ผ่าน) · `ui_checks.py` 19/19 (ข้าม A4e/A4f) · `ui_checks_touch.py` 19/19 · `ui_checks_phase3.py` 34/34 (23 เดิม + 11 ใหม่: เฉลยใน Lab ครบทุกแถว, นำไป /lab, แท็บเฉลยมี "เก็บเฉลย" ไม่มี "เก็บ Template" ×3 เงื่อนไข, ป้ายเฉลย 2 แบบในแท็บ mine, แก้เฉลยไม่มี fieldset visibility)
- ไม่มีไฟล์เทสต์ถาวร (`.py`/`.ts`) ใหม่สำหรับ T3b-2 เอง — ยืนยันผ่าน `ui_checks_phase3.py` (เพิ่ม FAKE stub ของ `learningApi` 5 ตัวใหม่) และเบราว์เซอร์จริงเท่านั้น ตามที่ระบุ

**ผลตรวจเบราว์เซอร์จริง (uvicorn, ไม่ใช้ `--reload`, ต่อ `viper_course_tmp` + vite `http://localhost:5173` — ใช้ `localhost` แทน `[::1]` ตามที่ขอ เพราะ `.env` ตั้ง `FRONTEND_URL=http://localhost:5173` ตรงกับ CORS allow_origins พอดี เปิดด้วย `[::1]` จะ mismatch origin กับ cookie และทำให้ fetch ที่ส่ง credentials ถูก CORS บล็อก จึงเบี่ยงไปใช้ host เดียวกับที่ตั้งค่าไว้จริง) — บัญชี 102/103/104 ตรวจ `/api/auth/me` ก่อนทุกครั้ง, สร้างบทใหม่ (77) ใต้คอร์ส 57 เพื่อเลี่ยงข้อมูลทดสอบเก่าของบท 76 — ครบทุกข้อ:**
1. `/teach/57` → "เฉลยใน Lab" ของบทที่ยังไม่มีเฉลย → แท็บว่าง "เฉลย: บทเรียนที่ 2" เปิดจริง
2. วาง image-input ×2 → อัปโหลดใหม่ 1 ไฟล์ (ผ่าน `uploadLessonAsset`, ยืนยัน request จริงไป `/api/lessons/77/assets`) และเลือกไฟล์ของบทที่มีอยู่แล้วอีก 1 ไฟล์ (เปลี่ยนเป็นไฟล์คนละภาพภายหลังเพื่อให้ matching มีความหมาย) → sift×2 → flann → homography → Start รันสำเร็จทุกโหนด (homography 38 inliers, จาก response จริงของ `/api/alignment/homography`)
3. วัดด้วย JS ตรง `payload.url`/`path`/`result.image` ของโหนด input ทั้งสอง = `/api/lesson-assets/54/file` และ `/api/lesson-assets/55/file` (ไม่มี host ทั้งคู่)
4. เก็บเฉลย → Modal ยืนยัน → "ใช้เลย" → toast "ใช้เป็นเฉลยของบทนี้แล้ว" → `GET /api/lessons/77/activity` ได้ `input_refs` 2 รายการตรงกับไฟล์ที่เลือก และ `GET /api/lessons/77/assets` เห็นไฟล์ทั้งสองอยู่ใน "ไฟล์สำหรับ Lab" ของบท
5. reload `/lab` แท็บเฉลยยังอยู่ครบ (localStorage คง `lessonContext`), กดเก็บเฉลยซ้ำได้ และ Modal บอก "เฉลยจะเปลี่ยนเป็น version 2 งานที่ส่งแล้ว 0 งานยังคงคะแนนเดิม" ตรงตามจริง (กด "ยังไม่ใช้" ไม่ยืนยันจริงเพื่อไม่ขยับ version โดยไม่จำเป็น)
6. คัดลอกโหนด image-input จากแท็บ Template ปกติ (ภาพจาก `/static/samples/1.png`) ด้วย Ctrl+C/Ctrl+V ข้ามแท็บ (clipboard ของ `useFlowHotkeys` อยู่ระดับ `FlowCanvas` เดียว ใช้ข้ามแท็บได้) มาวางในแท็บเฉลย → กด "เก็บเฉลย" ได้ 422 จริง (`invalid_refs` ชี้โหนดที่วาง) โหนดนั้นขึ้น fault (จุดสถานะ fault สว่างจริงใน DOM) และข้อความ "ไฟล์ input ต้องเป็นไฟล์ของบทนี้เท่านั้น" ขึ้นที่แถบล่าง (หลังแก้บั๊ก #1)
7. แท็บ Lab อิสระ ("Homography Estimation"): อัปโหลดภาพยังไปที่ `/api/upload`/`/static/uploads/...` จริง (ดูใน network) ไม่มีปุ่ม "เลือกไฟล์ของบท" และ "Template" ยังเปิด `SaveTemplateDialog` เดิมได้
8. หน้า Templates แท็บ "ของฉัน": เห็นป้าย "เฉลย · T3b-1 ไฟล์ของบท / บทเรียนที่ 2" เป็นลิงก์ไป `/teach/57`, หน้าต่างแก้ไขไม่มี fieldset visibility (ยังแก้ชื่อ/คำอธิบาย/ลบได้), "เปิดใน Lab" สลับกลับไปแท็บเฉลยเดิม (ไม่เปิดซ้ำ)
9. ผู้สอนอีกคน (teacherb, 103) เรียก `PUT /api/lessons/77/answer-template` ตรงๆ ด้วย cookie ของตัวเอง (ผ่าน curl ไม่ผ่านเบราว์เซอร์จริง เพื่อไม่แตะ session ของ browser pane) ได้ **403** ไม่ใช่ 404 ตามที่ระบุในสเปก — นี่คือพฤติกรรมเดิมของ `_require_managed_course` (server, ไม่ได้แก้ในงานนี้): คอร์สที่เผยแพร่แล้วมองเห็นได้ (404 สงวนไว้สำหรับคอร์ส/บทที่ซ่อน) แต่ไม่ใช่ผู้จัดการ → 403 ตรงตาม pattern เดิมของทั้งระบบ (อธิบายไว้ในคอมเมนต์ของ `_require_managed_course` เอง) ไม่ใช่บั๊ก จึงไม่แก้ server ตามที่ถูกห้าม — client (`AnswerAccessError`) จับทั้ง 403 และ 404 เป็นข้อความเดียวกันอยู่แล้ว ไม่กระทบผู้ใช้จริง

**ยังไม่ได้ตรวจ (T3b-2)**
- `yolo-dataset`/`annotations_by_image` ให้ใช้ไฟล์ของบทได้ — ตัดออกตามที่อธิบายข้างบน (ไม่อยู่ในสเปกทดสอบ ไม่ใช่ T3b-2 เองตัดสินใจทำ)
- การแก้ไฟล์ของบทพร้อมกันหลายคำขอ/concurrent save ของ "เก็บเฉลย" (race) — ไม่ได้ลองซ้อนจริง
- เทสต์ถาวร (pytest/Playwright แยกไฟล์) เฉพาะของ T3b-2 — ยังไม่มี มีแต่ `ui_checks_phase3.py` (mock) และเบราว์เซอร์จริงที่ทำตอนนี้
- T4 (หน้าออกแบบ) และ T6 (UI ผู้เรียน) — ยังไม่เริ่มตามที่สั่งห้าม


### [x] T4 UI: ผู้สอนออกแบบ Lab ของบท
- เกณฑ์รับ
  - [x] ปุ่ม "ออกแบบ Lab" ใน `/teach/:id` (ทั้งระดับบทและระดับคอร์ส ที่ตอนนี้ปิดด้วย `LAB_DESIGNER_LATER`) เปิดหน้าหรือ modal ออกแบบของบท
  - [x] ปุ่ม "สร้างเฉลยใน Lab" หรือ "แก้เฉลยใน Lab" (ใช้โหมดเฉลยจาก T3b) ถ้า Template เฉลยใหม่กว่าสำเนาที่ใช้อยู่ ให้แสดงปุ่ม "อัปเดตเฉลยจาก Template" พร้อมหน้ายืนยัน "เฉลยจะเปลี่ยนเป็น version N+1 งานที่ส่งแล้วยังคงคะแนนเดิม" (ไม่มีรายการให้เลือก Template แบบ Private ปกติแล้ว)
  - [x] ถ้าเฉลยมีโหนด input แต่ `input_refs` ว่าง ให้เตือน "เฉลยนี้ไม่มีภาพ input กรุณาแก้เฉลยใน Lab แล้วเลือกไฟล์ของบท"
  - [x] พรีวิวเฉลยแบบอ่านอย่างเดียว ใช้ React Flow ที่มีอยู่และไม่ต้องรัน (`AnswerPreview.tsx`, T4b):
    - คลิกโหนดแล้วสลับ ซ่อน / แสดงแบบล็อก / แสดงแบบแก้ได้ (คีย์บอร์ด Enter/Space ใช้ได้ด้วย)
    - มีป้ายสีบอกสถานะ (เทา/น้ำเงิน/เขียว พร้อมข้อความเสมอ) และปุ่ม "ซ่อนทั้งหมด" กับ "แสดงทั้งหมด (ล็อก)"
  - [x] เลือกชนิดโหนดในคลังเป็น checkbox ตามกลุ่ม ค่าเริ่มต้นไม่ติ๊กเลย ถ้ามีชนิดของโหนดที่ซ่อนแต่ไม่อยู่ในคลัง ให้เตือนสีเหลือง "ผู้เรียนจะเพิ่มโหนด X ไม่ได้"
  - [x] ช่องโจทย์ (Markdown พร้อมพรีวิว), รายการคำใบ้ (เพิ่ม ลบ เรียง), น้ำหนักโครงสร้างและผลลัพธ์ (รวม 100), ช่วงคลาดเคลื่อนรายโหนด (placeholder จาก `effective_tolerances`), ช่วงคะแนน (placeholder จาก `effective_score_bands`/`effective_max_score`) และเวลาตรวจ (ว่าง = ใช้ค่าของ admin)
  - [x] ปุ่ม "เอา Lab ออกจากบท" พร้อมกล่องยืนยันที่บอกข้อความ Q32 (จำนวนงานที่ส่งแล้วเป็น 0 เสมอจนกว่าจะมีตาราง submissions — คอมเมนต์ `// T9: แสดงจำนวนงานที่ส่งแล้ว` ไว้ในโค้ดแล้ว)
  - [x] ถ้าออกจากหน้าโดยยังไม่บันทึก ให้ถามก่อนเหมือน LessonEditor (`useBlocker` ของ react-router v7 ร่วมกับ `beforeunload`)
- ตรวจ: ผู้สอนเลือกเฉลย → ตั้งโหนด 2 ตัวเป็นล็อก → เลือกคลัง → เขียนโจทย์และคำใบ้ 2 ข้อ → บันทึก → reload แล้วค่าต้องคงอยู่ ผู้สอนอีกคนเปิดหน้านี้ไม่ได้
- ไฟล์: `src/platform/pages/TeachPage.tsx`, `src/platform/pages/LessonLabDesigner.tsx` (ใหม่), `src/platform/AnswerPreview.tsx`/`nodeState.ts` (ใหม่, T4b), `src/platform/openAnswerInLab.ts` (ใหม่, ดึงออกมาใช้ร่วมกับ T3b-2), `src/lib/learningApi.ts`, `src/platform/types.ts`, `src/routes.tsx`, `scripts/ui_checks_phase3.py`
- ขึ้นกับ: T3 · ขนาด: L → เกิน 5 ไฟล์ แยกพรีวิวโหนดเป็น T4b ตามที่กำหนด (ผลตรวจรวมอยู่ด้านล่าง ไม่แยกหัวข้อ เพราะตรวจพร้อมกันเป็นชิ้นเดียว)

#### ผลตรวจ T4 (1 ธ.ค. 2569, branch `lesson-lab`, ต่อจาก `ab5a277f`)

**UI ที่ทำ**
- `src/routes.tsx`: route ใหม่ `/teach/:courseId/lessons/:lessonId/lab` → `TeachLessonLabRoute` (สิทธิ์แบบเดียวกับ `TeachCourseRoute`: `TeachGuard` + `course.canManage`)
- `src/platform/openAnswerInLab.ts` (ใหม่): ดึง logic เปิดโหมดเฉลยออกจาก `TeachPage.tsx` ให้ `LessonLabDesigner.tsx` เรียกใช้ร่วมกัน (กลไกเดียวกันตามที่สั่ง ไม่สร้างจุดเปิดใหม่)
- `src/platform/pages/TeachPage.tsx`: Badge แถวบทเปลี่ยนเป็น `Lab v{version}` เมื่อมี `activitySummary`, ปุ่ม icon "ออกแบบ Lab" (aria-label ตามสเปก) ทุกแถว, ปุ่มระดับคอร์สเปิด `LabDesignerLessonPicker` (Modal รายชื่อบท ลิงก์ไปหน้าออกแบบของบทนั้น) — ปุ่มที่หน้า `/teach` (TeachHome) ยังปิดด้วย `LAB_DESIGNER_LATER` เหมือนเดิมตามที่สั่งห้ามแตะ
- `src/platform/pages/LessonLabDesigner.tsx` (ใหม่, ไฟล์หลัก): โหลด course+lesson+activity+answerTemplate ขนาน, ไม่เรียก GET/PUT ของ activity เลยถ้า `!course.canManage` (เช็กก่อน useEffect ของ activity ทำงาน), ฟอร์มทุกช่องเป็น string เทียบกับ baseline แบบ normalize แล้วคำนวณ diff ส่งเฉพาะ field ที่เปลี่ยนจริงให้ `updateLessonActivity`
- `src/platform/AnswerPreview.tsx` + `nodeState.ts` + `styles/AnswerPreview.css` (ใหม่, แยกเป็น **T4b** ตามเกณฑ์ไฟล์เกิน 5): พรีวิวด้วย React Flow จริง (`nodesDraggable=false`, `nodesConnectable=false`, node type เดียว `answerPreview` อ่าน label จาก `nodeCatalog`) ป้ายสถานะใช้ `Badge` ของแพลตฟอร์ม (neutral/blue/teal) จึงมีทั้งสีและข้อความเสมอ
- `src/lib/learningApi.ts`/`types.ts`: เพิ่ม `getLessonActivity` (404→null, role≠manager→`AnswerAccessError`), `updateLessonActivity` (ส่งเฉพาะ field ที่มีใน `changes`), `deleteLessonActivity`, และเปลี่ยน `useAsLessonAnswer` ให้คืน `LessonActivityDetail` แทน `void` (ผู้เรียกเดิมใน T3b-2 ไม่พัง เพราะไม่เคยใช้ return value)

**บั๊กที่พบระหว่างทำและแก้แล้ว**
1. **React Flow กลืน click จริงของเมาส์บนโหนดพรีวิว** เมื่อตั้ง `elementsSelectable={false}` — คลิกผ่าน Playwright (`force=True`) และคลิกเมาส์จริงในเบราว์เซอร์ไม่ถึง `onClick` ของโหนดเลย (แต่ JS `dispatchEvent` ตรงๆ ใช้ได้ ชี้ว่าเป็นที่ React Flow ดัก pointerdown ไว้) ตัดเงื่อนไขนี้ออก (ไม่จำเป็นอยู่แล้ว เพราะไม่ได้ใช้สไตล์ selected ของ React Flow) คลิกจริงกลับมาใช้ได้ปกติทั้งใน Playwright และเบราว์เซอร์จริง
2. **ขนาดที่แตะได้ของ checkbox คลังโหนดต่ำกว่า 32px** (เดิม label สูงแค่ 16.5px) — เพิ่ม `styles/LessonLabDesigner.css` ตั้ง `min-height: 32px` ให้ label ของทุก checkbox ยืนยันด้วย `getBoundingClientRect` ทั้งที่ 1440 และ 375

**ผลตรวจอัตโนมัติ**
- `npx tsc -b` ไม่มี error · `scripts/check.sh` = CHECK PASS (BE 730, SURF ล้ม 15 เท่าเดิม, FE lint/build ผ่าน) · `ui_checks.py` 19/19 (ข้าม A4e/A4f) · `ui_checks_touch.py` 19/19 · `ui_checks_phase3.py` **54/54** (34 เดิม + 20 ใหม่: ปุ่มออกแบบ Lab ครบทุกแถว + badge version, คลิก/คีย์บอร์ดวนสถานะครบ 3 แบบ, ซ่อน/แสดงทั้งหมดใช้ได้, คำเตือนคลังขึ้น-หายตรงกับโหนดที่ระบุ, น้ำหนักไม่ครบ 100 ปิดปุ่มบันทึกแล้วเปิดคืนเมื่อครบ, PUT ส่งเฉพาะ field ที่เปลี่ยนจริง (ดักค่าจาก route แล้วเทียบ keys), ถามก่อนออกจากหน้าที่ยังไม่บันทึก (ดักข้อความ dialog), ผู้ที่ไม่ใช่ผู้จัดการเห็น Empty)

**ผลตรวจเบราว์เซอร์จริง (uvicorn ไม่ใช้ `--reload` ต่อ `viper_course_tmp`, vite `http://localhost:5173` — เหตุผลเดียวกับ T3b-2 เรื่อง `[::1]` กับ CORS/cookie — บัญชี 102/103 ตรวจ `/api/auth/me` ก่อนทุกครั้ง ใช้บทเรียนที่ 2 (lesson 77, มีเฉลย image-input×2→SIFT×2→FLANN→Homography จาก T3b-2) และบทเรียนที่ 1 (lesson 76) สำหรับภาพหน้าจอ):**
1. ตั้งโหนด 2 ตัว (image-input ทั้งคู่) เป็นล็อกในพรีวิวจริง badge ขึ้น "แสดงแบบล็อก" ถูกต้อง
2. ติ๊กกลุ่ม Feature Extraction ไม่ติ๊ก Matching → เห็นคำเตือน "ผู้เรียนจะเพิ่มโหนด FLANN Matcher ไม่ได้ · ผู้เรียนจะเพิ่มโหนด Homography Align ไม่ได้" (สองคำเพราะ Object Alignment ก็ไม่ได้ติ๊กด้วย ตรงตามกติกาจริง ไม่ใช่แค่ FLANN)
3. เขียนโจทย์พร้อมดูพรีวิว Markdown, เพิ่มคำใบ้ 2 ข้อแล้วสลับลำดับด้วยปุ่มเลื่อน, ตั้งน้ำหนัก 30/70, ตั้ง tolerance ของ FLANN เป็น 20 → บันทึกสำเร็จ (toast "บันทึก Lab ของบทนี้แล้ว") ตรวจ response ของ `PUT /api/lessons/77/activity` จริง: `node_states` ล็อกถูกโหนด, `allowed_node_types: ["sift","surf","orb"]`, `hints` เรียงตามที่สลับ, `weights: {structure:30,result:70}`, `tolerances: {...:20.0}`, **`warnings: ["flannmatcher","homography-align"]` ตรงกับที่ client แสดงทุกตัวอักษร**
4. reload หน้า → ทุกค่าที่ตั้งไว้ (น้ำหนัก, tolerance, คำใบ้ตามลำดับ, โจทย์, checkbox คลัง) คงอยู่ครบ (ยืนยันด้วย JS อ่านค่า input ตรงๆ)
5. แก้โหนดอีกจุดโดยยังไม่บันทึกแล้วกด "กลับหน้าคอร์ส" → URL ไม่เปลี่ยน (กล่องยืนยัน native ถูกเรียกและปฏิเสธการออกจากหน้าเป็นค่าเริ่มต้นของเบราว์เซอร์ตามที่คาด ตรงกับที่ `ui_checks_phase3.py` ดักข้อความ "ทิ้งการแก้ไขที่ยังไม่บันทึก?" ได้จริงในข้อก่อนหน้า)
6. "แก้เฉลยใน Lab" → ลบโหนดทดสอบเก่าที่หลงเหลือจากรอบตรวจ T3b-2 (ภาพ `/static/samples/...` ที่เคยทำให้ 422) ออกจาก canvas → "เก็บเฉลย" สำเร็จ → กลับหน้าออกแบบเห็นปุ่ม "อัปเดตเฉลยจาก Template" → ยืนยัน Modal (ข้อความตรงสเปกทุกคำ) → toast "อัปเดตเฉลยเป็น version 2 แล้ว" หน้าแสดง "version 2" และ node_states ของโหนดที่ id+type ตรงกัน (image-input ทั้งคู่) ยังคงเป็นล็อกตามที่ server คงค่าไว้ให้
7. "เอา Lab ออกจากบท" → ยืนยัน → กลับ `/teach/57` อัตโนมัติ, badge ของบทนั้นกลับเป็น "ยังไม่มี Lab" และ `GET /api/lessons/77/activity` ได้ **404** จริง (ยืนยันด้วย fetch)
8. ผู้สอนอีกคน (teacherb, 103) ยิง `PUT /api/lessons/76/activity` และ `GET .../activity` ตรงๆ ผ่าน curl (ไม่ผ่าน browser pane เพื่อไม่แตะ session ของ browser pane) ได้ **403**/**404** ตามลำดับ และ `GET /api/courses/57` ของ teacherb ได้ `can_manage: false` ตรงกับเงื่อนไขที่ `LessonLabDesigner` ใช้ตัดสินใจแสดง Empty — **ไม่ได้ถ่ายภาพหน้า Empty จริงของ teacherb ในเบราว์เซอร์**: เบราว์เซอร์ที่ใช้ตรวจมี cookie `viper_session` เป็น HttpOnly ติดตัวจากการ login จริงของผู้ใช้ก่อนหน้านี้ ทำให้ `document.cookie = ...` เขียนทับเพื่อสลับบัญชีไม่ได้อีก (เบราว์เซอร์บล็อกการเขียนทับคุกกี้ HttpOnly ด้วย JS ตามสเปก) จึงยืนยันด้วย curl ตรงไปที่ backend แทน ประกอบกับเทสต์อัตโนมัติ (ui_checks_phase3.py, มี canManage:false จำลองไว้) ที่ยืนยันแล้วว่าโค้ดฝั่ง client แสดง Empty "ไม่มีสิทธิ์" ถูกต้องเมื่อ `canManage` เป็น false

**ภาพหน้าจอ** (1440 และ 375, ทั้งสองธีม, วัด contrast/ขนาดที่แตะได้ด้วย JS):
- ป้ายสถานะ (ซ่อน/ล็อก/แก้ได้) contrast ≥ 4.5:1 ทั้งสองธีม (มืด 6.5–6.8:1, สว่าง 4.7–5.5:1)
- ขนาดที่แตะได้ของ checkbox คลังโหนดและปุ่มเลื่อน/ลบคำใบ้ = 32×32px ทั้งสองขนาดจอ (แก้บั๊ก #2 ข้างบนแล้ว)
- ที่ 375px ไม่มี scroll แนวนอนนอกกรอบพรีวิว (`scrollWidth === clientWidth === 375`) Modal "เอา Lab ออกจากบท" พอดีจอ

**ยังไม่ได้ตรวจ**
- การแก้ activity พร้อมกันหลายคำขอ (race) บน PostgreSQL จริง
- ภาพหน้าจอ Empty "ไม่มีสิทธิ์" ของผู้สอนอีกคนในเบราว์เซอร์จริง (ติดข้อจำกัดคุกกี้ HttpOnly ตามที่อธิบายข้างบน ยืนยันด้วย curl + เทสต์อัตโนมัติแทน)
- T5 (draft/งานเทรนใน DB) ทำแล้ว (ดูผลตรวจ T5) และ T6 (UI ผู้เรียน) — ยังไม่เริ่มตามที่สั่งห้าม

### [x] T5 ★ Backend: draft และงานเทรนที่เก็บใน DB
- เกณฑ์รับ
  - [x] (TODO จาก T3) เก็บจำนวนคำใบ้ที่เปิดไว้ใน draft: `hints/next` เลิกเชื่อ `opened` จาก client แล้วอ่านและเขียน `lesson_drafts.hints_opened`
  - [x] model `LessonDraft` (unique lesson_id + user_id) พร้อม endpoint `GET/PUT /api/lessons/{id}/draft` (เฉพาะเจ้าของ draft ที่เป็นผู้ลงทะเบียน active หรือผู้จัดการ) ตอน PUT ให้ server ตรวจว่า:
    - โหนดที่ locked ตรงกับเฉลย (ถ้าไม่ตรง แทนด้วยค่าจากเฉลย)
    - ทุกโหนดเป็นชนิดที่อยู่ในคลังของบท หรือเป็นโหนดที่แสดงจากเฉลย (ไม่งั้นตอบ 422)
    - ไฟล์ input อ้างเฉพาะไฟล์ของบทนั้น
  - [x] model `TrainingJob` ย้ายสถานะงานเทรนจาก `_training_jobs` (`detection.py:24`) ไปเก็บใน DB:
    - เก็บ user_id, lesson_id (nullable), สถานะ, epochs, model_path และ metrics
    - งานที่ไม่ได้มาจากบทยังทำงานเหมือนเดิม
    - ตอน server เริ่ม งานที่ค้างสถานะ running ให้เปลี่ยนเป็น `failed` พร้อมเหตุผล *(ใช้ชื่อ `fault` แทน เพราะหน้าเว็บอ่านเฉพาะ `fault`/`canceled` ที่ detection.tsx:104–109)*
  - [x] ในบทเรียน `POST /api/detection/train/start` ต้องรับ `lesson_id` และบังคับ `epochs ≤ ceil(epoch ในเฉลย × 1.15)` ถ้าเกินตอบ 422 พร้อมเพดาน
  - [x] เทสต์:
    - draft ของคนอื่นเปิดไม่ได้
    - แก้โหนด locked แล้วถูกแทนด้วยค่าเฉลย
    - ใช้ชนิดโหนดนอกคลังได้ 422
    - เทรนเกินเพดานได้ 422
    - งานเทรนยังอยู่หลังสร้าง app ใหม่ (จำลองการรีสตาร์ต)
    - Lab อิสระยังเทรนได้เหมือนเดิม
- ไฟล์: `server/models.py`, `server/schemas.py`, `server/routers/lesson_activities.py`, `server/routers/detection.py`, `tests/test_lesson_drafts.py`, `tests/test_training_jobs.py`, `tests/test_yolo_adapter.py` (แก้ 2 เทสต์เดิมให้ส่ง user และใช้ฐานของเทสต์), `tests/test_lesson_activities.py` (เพิ่ม assert), `server/main.py` (router + lifespan)
- ขึ้นกับ: T3 · ขนาด: M

#### ผลตรวจ T5
- **ตารางใหม่:** `lesson_drafts` (unique lesson_id+user_id, hints_opened, activity_version, workflow) และ `training_jobs` (job_id unique, user_id, lesson_id SET NULL, status, epochs, current/total_epochs, progress, message, error, cancel_requested, result) สร้างด้วย create_all ไม่แตะตารางเดิม จึงไม่ต้องมี `_ensure_*_columns` ใหม่
- **endpoint ใหม่:** `GET/PUT /api/lessons/{id}/draft` · `POST /train/start` รับ `lesson_id` และต้องล็อกอิน · GET/cancel ของ job เฉพาะเจ้าของหรือ admin (คนอื่น 404 ข้อความเดียวกับไม่มีงาน) · `/train` แบบรอผลรับ `lesson_id` ไม่ได้ (422 บอกให้ใช้ `/train/start`)
- **draft:** PUT ตัดผลรัน (ใช้ `answer_from_workflow`) → ตรวจ 413 (>1 MB) → โหนด editable ต้อง type ตรงเฉลย → โหนดอื่นต้องอยู่ใน `allowed_node_types` → `_check_asset_refs` (ข้ามโหนด locked) → แทนโหนด locked ด้วยค่า `_starter_workflow` แต่เก็บ position ของผู้เรียน และเติมกลับถ้าหาย · `lesson_state` มาจาก server เท่านั้น · audit `draft.save` details มีแค่ lesson_id และจำนวนโหนด
- **hints/next:** นับใน draft ใน transaction เดียวกัน (สร้าง draft จาก starter ถ้ายังไม่มี) ไม่ใช้ `opened` ของ client ผู้จัดการยังได้ 404 · **`saved` ใน GET = มีแถวอยู่** ดังนั้นผู้เรียนที่เปิดคำใบ้ก่อนบันทึกจะเห็น `saved=true` (workflow ยังเป็น starter) T6 ต้องรู้เรื่องนี้
- **งานเทรน:** DB เป็นที่เก็บหลัก ใช้ session สั้นของตัวเองผ่าน `dependency_overrides` เหมือน `_lesson_asset_storage_key` · `cancel_requested` อยู่ในหน่วยความจำของงานที่รัน (ไม่เปิด DB ทุก batch) เขียน DB เมื่อจบแต่ละ epoch · snapshot ยังมี key ชุดเดิม (`job_id,status,current_epoch,total_epochs,progress,message` + `error`/`result`/`cancel_requested` เมื่อมีค่า) ไม่มี user_id/lesson_id · ชื่อสถานะ `fault`/`canceled` เดิม
- **เพดาน epoch:** 404 (บทมองไม่เห็น/ไม่ใช่ผู้ลงทะเบียน/ไม่มี activity) → 422 "บทนี้ไม่มีการเทรน" → 422 `{message, limit}` ช่วง 1–300 ของ Lab อิสระไม่เปลี่ยน
- **เริ่ม server:** `fail_interrupted_jobs()` ใน lifespan เปลี่ยน queued/running เป็น `fault` ข้อความ "server เริ่มใหม่ระหว่างเทรน กรุณาเทรนใหม่" ทำงานแม้ `AUTO_CREATE_TABLES=false` (ข้ามเงียบถ้ายังไม่มีตาราง)
- **เทสต์:** `test_lesson_drafts.py` 21 + `test_training_jobs.py` 11 = 32 ใหม่ · คำสั่งตามที่สั่ง (5 ไฟล์) ผ่าน **168** · แก้เทสต์เดิมโดยไม่ลบ: `test_yolo_adapter.py` 2 ตัวที่เรียกฟังก์ชันตรงๆ (ส่ง user และใช้ฐาน SQLite ของเทสต์เพราะงานอยู่ใน DB แล้ว) และเพิ่ม assert ใน test hints ของ `test_lesson_activities.py` (ค่า `opened` จาก client ไม่มีผล)
- **ย้อนโค้ดแล้วเทสต์ล้มจริง:** ปิดการแทน/เติมโหนด locked → ล้ม 2 (`test_a_changed_locked_node_is_put_back_but_its_position_stays`, `test_a_deleted_locked_node_comes_back`) · ปิดการตรวจเพดาน epoch → ล้ม 1 (`test_epochs_over_the_ceiling_are_422_with_the_limit`) คืนโค้ดแล้ว
- **check.sh:** `CHECK PASS` BE ผ่าน 762 (730+32) ล้ม 15 (SURF เท่าเดิม) lint 0/0 build 0 node --test 12 · `npx tsc -b` ไม่มี error · ui_checks 19/19 (ข้าม A4e/A4f) · phase3 54/54 · touch 19/19 (ไม่ได้แก้ frontend)
- **uvicorn จริงบน `viper_course_tmp` (ไม่ใช้ --reload, curl, ตรวจ `/api/auth/me` ทุกบทบาท: teachera=102, teacherb=103):**
  1. teacherb (ผู้เรียนที่ลงทะเบียนคอร์ส 57) GET draft บท 76 → starter (img1 locked, feat1 editable) `saved=false`
  2. PUT โดยเปลี่ยน img1 เป็น sift + url `/static/uploads/evil.png` + ย้ายตำแหน่ง → 200 ได้ `image-input` `locked` ค่าเฉลย position {55,66} คงอยู่ ไม่มี "evil"
  3. hints/next ส่ง `opened:99` 2 ครั้ง → ได้ข้อ 0 แล้วข้อ 1 · `hints_opened=2`
  4. Lab อิสระ `/train/start` (dataset ตัวอย่าง epochs=1, size 64) → success ใน ~10 วินาที (รวมโหลดโมเดล)
  5. งาน epochs=40 สถานะ running → `kill -9` uvicorn → เปิดใหม่ → GET ได้ `fault` พร้อมข้อความ "server เริ่มใหม่ระหว่างเทรน กรุณาเทรนใหม่" (งาน success ก่อนหน้ายังอยู่ครบหลังรีสตาร์ต)
  6. teacherb GET job ของ teachera → 404 "Training job not found" · เทรนด้วย `lesson_id=76` (ไม่มี yolo-train) → 422 "บทนี้ไม่มีการเทรน"
  - ปิด :8000 แล้ว · `viper_db` ไม่มีตาราง `lesson_drafts` และ `training_jobs` (ตรวจชื่อตารางอย่างเดียว ไม่เขียน)
- **ยังไม่ได้ตรวจ:** (1) เทสต์ที่ job thread เขียน DB พร้อมกับ request ใช้ SQLite StaticPool การเขียนพร้อมกันจริงบน PostgreSQL ตรวจแค่ในการรัน uvicorn ข้างบน (2) การแย่งสร้าง draft พร้อมกันของผู้ใช้เดียวกัน (มี IntegrityError fallback แต่ไม่มีเทสต์) (3) เพดาน epoch กับ yolo-train ผ่าน uvicorn จริง ตรวจด้วยเทสต์เท่านั้น (4) ยังไม่มีงานเก่าที่มาจาก dict ในหน่วยความจำให้ย้าย · T6 ยังไม่เริ่ม

### [x] T6 UI: Lab ของบท (ฝั่งผู้เรียน)
- เกณฑ์รับ
  - [x] ใช้กลไก "โหมด Lab ของบท" จาก T3b (mode=lesson) ห้ามสร้างกลไกเปิด Lab แยกใหม่ โหนด input ของผู้เรียนเลือกได้เฉพาะไฟล์ของบท ซึ่งรวมไฟล์ที่ผู้สอนใช้ในเฉลย ผู้เรียนจึงใช้ input ชุดเดียวกับผู้สอน (plan ข้อ 34)
  - [x] ปุ่ม "เปิด Lab ของบทนี้" ใน `/lessons/:id` (ตอนนี้ปิดด้วย `LESSON_LAB_LATER` ที่ CoursesPage.tsx:29 ซึ่ง todo เดิมเขียนผิดเป็น `LAB_DESIGNER_LATER`) เปิดใช้ได้เมื่อบทมี activity และผู้เปิดเป็นผู้ลงทะเบียน active หรือผู้จัดการ แล้วเปิด `/lab` ใน **โหมดบทเรียน** ผ่าน `labBridge`:
    - แท็บ workflow แยกของบท ชื่อ "บท: {ชื่อบท}"
    - โหลด draft จาก server ถ้าไม่มี ให้โหลด workflow เริ่มต้น
    - บันทึก draft อัตโนมัติ (debounce 2 วินาที) และมีสถานะ "บันทึกแล้ว"
  - [x] ในโหมดบทเรียน:
    - คลังโหนดแสดงเฉพาะชนิดที่อนุญาต
    - โหนด locked ลบไม่ได้และแก้พารามิเตอร์ไม่ได้ (มีไอคอนกุญแจ)
    - โหนดที่ใช้ input เลือกได้เฉพาะไฟล์ของบท (ซ่อนปุ่มอัปโหลด)
    - ช่อง epoch แสดง "บทนี้ตั้งได้สูงสุด N epoch"
  - [x] แผงโจทย์ข้าง canvas แสดงโจทย์ (Markdown) ปุ่ม "ดูคำใบ้ถัดไป" (k/n) และปุ่ม "ส่งงาน" ซึ่งยังปิดอยู่จนถึง T10 โดยตั้ง title "การส่งงานจะเปิดในระยะถัดไป"
  - [x] ผู้สอนกด "พรีวิวแบบผู้เรียน" จากหน้าออกแบบ แล้วเห็นเหมือนผู้เรียน แต่ไม่บันทึก draft
  - [x] Lab อิสระ (`/lab` แท็บปกติ) ทำงานเหมือนเดิมทุกอย่าง (คลังครบ, อัปโหลดได้ และไม่มีแผงโจทย์)
  - [x] คอร์ส Archived เปิด Lab ของบทและรันได้ (Q181: เทสต์ server เปิด activity, บันทึก draft, รัน otsu, ส่งงานได้ 409) · ยังไม่ได้ลองในเบราว์เซอร์
- ตรวจ:
  - ผู้เรียน: เปิด Lab ของบท → เห็นเฉพาะโหนดที่ผู้สอนเปิด → ลบโหนด locked ไม่ได้ → เพิ่มโหนดจากคลังที่จำกัด → เลือกภาพจากไฟล์ของบท → รัน → เปิดคำใบ้ 1 ข้อ → ปิดเบราว์เซอร์แล้วเปิดจาก context ใหม่ ต้องได้ draft และคำใบ้ที่เปิดไว้ครบ
  - Lab อิสระ: ยังเพิ่มโหนดทุกชนิดและอัปโหลดภาพได้
  - ui_checks ของ Lab ต้องผ่านเท่าเดิม
- ไฟล์: `src/pages/LabPage.tsx` (เฉพาะการแยกโหมด), `src/components/sidebar.tsx` (กรองคลัง), `src/platform/labBridge.ts`, ไฟล์ใหม่ `src/platform/LessonLabPanel.tsx`, `src/lib/learningApi.ts`
- ขึ้นกับ: T4, T5 · ขนาด: L (ให้แยกเป็น T6a โหมดบทเรียน + draft และ T6b ล็อกโหนด + ไฟล์ของบท + epoch ถ้าเกิน 5 ไฟล์ต่อ commit)

#### ผลตรวจ T6
- **T6a:** `DraftView` เพิ่ม `opened_hints` (เทสต์ `test_a_draft_returns_only_the_hints_already_opened` ยืนยันว่าคำใบ้ที่ยังไม่เปิดไม่หลุด) · `learningApi.ts`: `getLessonLearnerActivity` (throw `ManagerViewError` ถ้าได้ manager view), `getLessonDraft`, `saveLessonDraft` (ส่ง 422/413 ต่อเป็น `DraftRejectedError` พร้อม node_ids/invalid_refs), `openNextHint` · `LessonLabContext.mode` เพิ่ม `'preview'` และ `panel` · ใช้ `labBridge.pushAnswer` ตัวเดิม LabPage รองรับ 3 โหมด (แท็บ "บท: …" "พรีวิว: …" ไม่เปิดซ้ำ) · แท็บ lesson: draft ใน server ชนะแท็บเก่าใน localStorage ถ้าโครงสร้างต่างกัน ถ้าเหมือนกันคงแท็บเดิม (ผลรันไม่หาย) · autosave: เทียบ "โครงสร้าง" (`draftSync.ts`: id, type, ตำแหน่ง, params, ไฟล์ input, เส้นเชื่อม ไม่รวมผลรัน/สถานะ) debounce 2 วินาทีหลัง FlowCanvas ส่งการเปลี่ยนแปลง (FlowCanvas debounce เองอีก 1 วินาที รวม ~3 วินาที) · 422 → `setNodeFaults` ที่ node_ids/invalid_refs · response ที่แทนโหนด locked → แทนเฉพาะโหนดนั้นด้วย `restoreSnapshot` ผลรันโหนดอื่นอยู่
- **แผงโจทย์** (`LessonLabPanel.tsx`): เป็นคอลัมน์ข้าง canvas (ครั้งแรกทำเป็น overlay แล้วเทสต์พบว่าทับโหนดขวา จึงเปลี่ยน) จอ <768px เป็นแถบลอยล่าง เริ่มแบบพับ · ปุ่ม "ส่งงาน" disabled title "การส่งงานจะเปิดในระยะถัดไป" (`SUBMIT_LATER`)
- **ทางเข้า:** `/lessons/:id` เปิดปุ่มเมื่อมี `activitySummary` (ก่อนหน้านี้ส่วน Lab ไม่แสดงเลยเพราะ `found.activity` เป็น null เสมอ) ผู้จัดการคอร์สกดปุ่มนี้ได้พรีวิว (GET activity ของผู้จัดการเป็น manager view ผู้เรียนฟังก์ชันจึง throw) · หน้าออกแบบมีปุ่ม "พรีวิวแบบผู้เรียน" ใช้ `starterWorkflow.ts` (กติกาเดียวกับ `_starter_workflow`) ไม่เรียก draft/hints · `LESSON_LAB_LATER` ยังอยู่พร้อมคอมเมนต์
- **T6b:** คลัง (`sidebar.tsx`) กรองตาม `allowed_node_types` ถ้าว่างขึ้น "บทนี้ไม่ให้เพิ่มโหนด" และ `addNode`/`addNodeAt` ใน FlowCanvas กรองซ้ำ (ครอบคลุมคลิก ลาก และการลากด้วยนิ้ว) · โหนด locked: `deletable:false` ตอน `restoreSnapshot`, ห่อด้วย `platform/lessonLockedNode.tsx` ที่ FlowCanvas จุดเดียว (กุญแจ ปิดปุ่มตั้งค่าผ่านเครื่องหมาย `data-settings-icon` ที่เพิ่มใน `SettingsSlidersIcon` ไฟล์เดียว, ปิดช่องกรอก, โหนด input ปิดปุ่มเลือกไฟล์) ไม่แก้ไฟล์โหนดทีละไฟล์ · ปิดทางลบอื่นที่พบ: `doDelete` ใน `useFlowHotkeys` (Delete/Backspace ผ่าน window) และปุ่ม Clear ข้ามโหนด `deletable:false`, วาง (paste) ไม่คัดลอก `lesson_state`/`deletable` · input ของผู้เรียนซ่อนปุ่มอัปโหลด (`ImageInputNode`, `MultiImageInputNode`: ซ่อนเมื่อ mode ไม่ใช่ answer) · `YoloNodes` แสดง "บทนี้ตั้งได้สูงสุด N epoch" และคำเตือนเหลืองเมื่อเกิน · runner YOLO Train ส่ง `lesson_id` เมื่อ FlowCanvas ใส่ `data.lessonId` (เฉพาะแท็บ lesson) ข้อความ 422 ขึ้นที่โหนด (`description`); `lib/api.ts handleResponse` แปลง detail แบบ object `{message, limit}` เป็นข้อความ (เดิมได้ "[object Object]")
- **เทสต์:** BE 22 ใน test_lesson_drafts (+1) `check.sh` = CHECK PASS (BE 763 = 762+1, SURF ล้ม 15, lint 0/0, node --test 12) · `tsc -b` ผ่าน · `ui_checks.py` 19/19 (ข้าม 1) · `ui_checks_touch.py` 19/19 · `ui_checks_phase3.py` **110/110** (54 เดิม + 56 ใหม่ ใช้ learningApi จำลอง รวมเทียบ starter ฝั่ง client กับ `_starter_workflow` ของ server ด้วย activity ตัวอย่างที่มี edge handle, node hidden และ state ของ id ที่ไม่มีอยู่)
- **วัดด้วย JS (หน้า mock ที่ 1440/375 สว่าง/มืด):** ไม่มี scroll แนวนอน · ปุ่มในแผง ≥ 32px · 1440 แผงอยู่ข้าง canvas ไม่ทับ · 375 แผงแบบเปิด สูง 162px canvas เหลือ 434px = 53% ของจอ 812px (ผ่านเกณฑ์ ≥ 50%) · พื้น/ตัวอักษรของแผง สว่าง rgb(255,255,255)/rgb(37,40,49) มืด rgb(28,32,43)/rgb(232,235,243)
- **เบราว์เซอร์จริง (uvicorn ไม่ใช้ --reload บน `viper_course_tmp` ด้วย SESSION_SECRET สุ่มใหม่ต่อรอบ + vite `[::1]:5173`, cookie ใส่ใน Playwright `new_context()` ของ teachera 102 / teacherb 103 / learner 104 เท่านั้น ตรวจ `/api/auth/me` ทุก context, สคริปต์อยู่ใน scratchpad และลบแล้ว):**
  1. ผู้สอน (บท 76): image-input ×2 locked, SIFT ×2 editable, คลังติ๊ก Matching + Object Alignment บันทึก (PUT activity) → "พรีวิวแบบผู้เรียน" เห็น 4 โหนด แผงมีป้ายพรีวิวและคำใบ้ทั้งหมด และ **ไม่มี request ที่ไม่ใช่ GET เลยใน 5 วินาที** (ไม่มี PUT draft)
  2. ผู้เรียน (บท 77, ไฟล์ของบท 54/55): เห็น 4 โหนด+แผงโจทย์ · Backspace บน image-input → ยังอยู่ · ลากเพิ่ม FLANN และ Homography จากคลังที่จำกัด ต่อเส้น รัน → **FLANN 38 inliers / 52 good matches, Homography "Alignment complete — 38 inliers"**
  3. request ของ sift ใช้ `image_path:"/api/lesson-assets/54/file"` และ `/55/file` · ไม่มีปุ่ม Choose Image ในแท็บบท (มีแต่ "เลือกไฟล์ของบท")
  4. เปิดคำใบ้ 1 ข้อ → ปิด context → context ใหม่ของบัญชีเดิม ได้ draft 6 โหนด + คำใบ้ข้อ 1 ตรงเดิม (เส้นเชื่อม: ตรวจ draft ใน server มีครบ 5 เส้นหลังรอ debounce)
  5. PUT draft ผ่าน fetch ที่แก้โหนด locked (เปลี่ยน type เป็น sift + url evil) → 200 ได้ `image-input` payload เท่าค่าเฉลย ไม่มี "evil"
  6. teacherb (ยกเลิกลงทะเบียนแล้ว): หน้าบทขึ้น "ต้องลงทะเบียนก่อนเปิดบทเรียน" ไม่มีปุ่ม Lab · GET draft 404 · GET activity 404
  7. Lab อิสระ: ไม่มีแผงโจทย์ คลังมี SIFT/Image Input · ลากเพิ่มได้ · อัปโหลดผ่าน `/api/upload` ได้ 200
  8. แท็บเฉลย (ผู้สอน): ยังมี Choose Image และ "เลือกไฟล์ของบท" และปุ่ม "เก็บเฉลย"
  9. บท 76 ตั้งเฉลยเป็น yolo-train (epochs 10 → เพดาน 12): เห็น "บทนี้ตั้งได้สูงสุด 12 epoch" กรอก 20 ขึ้นคำเตือนเหลือง รัน → `POST /train/start` 422 และโหนดแสดง "epoch เกินเพดานของบทนี้ (สูงสุด 12)"
  - วัดจริง (บท 77): ไม่มี scroll แนวนอนที่ 1440/375 ทั้งสองธีม · ปุ่มในแผง 32px · กุญแจ 2 อัน · 375 canvas เหลือ 434/812 = 53% · พื้นแผงสว่าง rgb(255,255,255)/rgb(37,40,49) มืด rgb(28,32,43)/rgb(232,235,243)
  - ข้อมูลทดสอบ: ไฟล์ของบท 76 หายจาก storage (404) จึงใช้บท 77 รัน · ปิด :8000 และ vite แล้ว
- **พบจากการตรวจจริง (ยังไม่แก้):** autosave มี debounce ~3 วินาที และไม่ flush ตอนปิดหน้า ถ้าปิดเบราว์เซอร์ภายใน ~3 วินาทีหลังแก้ ครั้งสุดท้ายจะหาย (เส้น FLANN→Homography หายในรอบแรกด้วยเหตุนี้ รอบที่รอครบบันทึกครบ 5 เส้น)
- **ข้อสังเกต/ความเสี่ยงที่ยังไม่แก้:** (1) ถ้าผู้สอนแก้สถานะโหนดหลังผู้เรียนมี draft แล้ว draft เก่าจะไม่ถูกปรับตาม (มี `activity_version` ใน draft แต่ฝั่ง client ยังไม่เทียบ) (2) `saved` ของ draft ไม่ได้ใช้เป็นสถานะบันทึก ใช้สถานะจาก PUT จริงในแผงแทน (3) autosave ทำงานเฉพาะแท็บ lesson ที่ active อยู่

#### T6 ต่อท้าย: บันทึก draft ตอนออกจากหน้า + แจ้งเมื่อ Lab เปลี่ยนเวอร์ชัน
- **flush draft (เฉพาะแท็บ lesson ที่มีการแก้ค้าง):** `visibilitychange` เป็น hidden และ `pagehide` → `fetch(PUT, keepalive:true, credentials:'include')` (`lib/draftKeepalive.ts` ไม่ใช้ sendBeacon) ถ้า body > 60 KB ไม่ส่งแต่ `beforeunload` ถามแทน ("ยังบันทึกไม่เสร็จ ออกจากหน้านี้ไหม?" เบราว์เซอร์สมัยใหม่แสดงข้อความของตัวเองแทน) · ออกจาก /lab ภายในแอป (`active` เป็น false), สลับ/เพิ่ม/ปิดแท็บ และเปิดแท็บเฉลย/พรีวิวผ่าน bridge → flush ด้วย PUT ปกติทันที · อ่านโหนดจาก canvas จริงตอน flush (tabs ตามหลัง ~1 วินาที) · preview/answer ไม่ทำอะไร
- **draft เวอร์ชันเก่า:** `draft.activityVersion < activity.version` → แถบ "ผู้สอนแก้ Lab นี้แล้ว (v{เก่า} → v{ใหม่})" ในแผงโจทย์ · "เริ่มใหม่จากโจทย์ล่าสุด" (กล่องยืนยัน → ดึง starter ล่าสุด → PUT → แทนที่ canvas) · "ทำต่อจากงานเดิม" (PUT draft เดิม → โหนด locked ที่ server เติม/แก้ปรากฏ) ทั้งสองทางอัปเดตแผงจาก learner view ใหม่ และคำใบ้ที่เปิดไว้มาจาก response (`opened_hints`) จึงอยู่ครบ
- **เทสต์:** `ui_checks_phase3.py` 131/131 (110 เดิม + 21 ใหม่) · `check.sh` CHECK PASS (BE 763, SURF ล้ม 15, node --test 12) · `tsc -b`, lint ผ่าน · `ui_checks.py` 19/19 (ข้าม 1) · `ui_checks_touch.py` 19/19
- **สาเหตุที่ไฟล์ของบท 76 หาย (ไม่ได้ลบ ไม่ได้แก้):** แถว `lesson_assets` 52/53 ยังอยู่ (`deleted_at` ว่าง) `storage_key` = `lesson_assets/76/b857dfb3….png` และ `…/65cdbf5e….png` ไฟล์ยังอยู่จริงที่ `<scratchpad ของเซสชันนี้>/storage-tmp/lesson_assets/76/` สคริปต์ตรวจ T1/T3/T3b-1 ตั้ง `VIPER_STORAGE_DIR` ไปที่ scratchpad (ยืนยันจากโค้ดตรวจในทรานสคริปต์: `assert … "scratchpad" in utils_io.STORAGE_DIR`) ส่วนรอบตรวจ T3b-2 เป็นต้นมารัน uvicorn โดยไม่ตั้งตัวแปรนี้ จึงอ่าน `<repo>/storage/` ซึ่งมีแค่ `lesson_assets/2` และ `/77` (77 สร้างหลังเปลี่ยนมาใช้ค่าเริ่มต้น เวลา 20:29 ตรงกับ mtime ของโฟลเดอร์) ฐานเดียวกันแต่ storage คนละที่ → 404 · ไม่มีโค้ดหรือเทสต์ที่ลบไฟล์ใน `storage/` (`os.remove` ใน `server/` ลบเฉพาะไฟล์ `.part`/ไฟล์ที่ request นั้นเขียนเอง, `conftest.py` ตั้ง `VIPER_STORAGE_DIR` เป็น temp ของเทสต์, `rmtree` ที่พบเป็นของแคชปก Template) · แถว 60–75 เป็นกรณีเดียวกัน (ไฟล์ไม่อยู่ใน `<repo>/storage/`)
- **เบราว์เซอร์จริง (uvicorn ไม่ใช้ --reload บน `viper_course_tmp`, SESSION_SECRET สุ่มใหม่, new_context ของ teachera 102 / learner 104, ตรวจ `/api/auth/me` ทุก context, ลบสคริปต์แล้ว):** (1) ผู้เรียนลบเส้น 1 เส้นแล้วออกจากหน้า (`about:blank` → pagehide) ภายใน ~0.3 วินาที → context ใหม่: draft ใน server มี 1 เส้น (เดิม 2) `saved=true` และเปิด Lab ใหม่เห็น 1 เส้น (2) ผู้สอนอัปเดตเฉลยใหม่ (v7→v8) และเปลี่ยน FLANN จาก hidden เป็น locked → ผู้เรียนเปิดใหม่เห็นแถบ "ผู้สอนแก้ Lab นี้แล้ว (v7 → v8)" กด "ทำต่อจากงานเดิม" → PUT draft 1 ครั้ง โหนด FLANN ปรากฏพร้อมกุญแจ แถบหาย draft ใน server เป็น v8 · ไม่ได้ตรวจในเบราว์เซอร์จริง: ปุ่ม "เริ่มใหม่", beforeunload ของ draft > 60 KB (ตรวจด้วยเช็กจำลองเท่านั้น), การเปลี่ยนสถานะโหนดอย่างเดียวไม่เพิ่ม version (server เพิ่มเฉพาะเมื่อเปลี่ยนเฉลย) จึงไม่ขึ้นแถบ


### จุดตรวจ 2
- [ ] `CHECK PASS`, tsc และสคริปต์ UI ผ่าน และผ่าน uvicorn/vite จริงอย่างน้อย 1 รอบ
- [ ] **ให้ผู้ใช้ลองออกแบบ Lab และเปิดในฐานะผู้เรียนก่อนเริ่ม T7**

### [x] T6b ★ Backend: เกณฑ์การตรวจและ Lab ที่ไม่มีเฉลย (plan ข้อ 38–44, `tasks/lab-grading-spec.md`)
- เกณฑ์รับ
  - [x] คอลัมน์ `lesson_activities.criteria` (JSON) + schema ตาม spec ส่วนที่ 2 ตรวจน้ำหนักรวม 100, metric ตรงกับชนิดผล, `custom` ต้องมี `zero_at`/`full_at`
  - [x] activity เดิม: แปลงเป็นเกณฑ์อัตโนมัติตอนอ่าน (ผลลัพธ์เทียบเฉลย + ช่วงคลาดเคลื่อนเดิมย้ายเข้าเกณฑ์จำนวน) คง `weights`/`tolerances` ไว้ ไม่ลบ
  - [x] สร้างเกณฑ์จากเฉลยตอน `set_answer`: เพิ่มเฉพาะชนิดผลที่ยังไม่มี ไม่ทับเกณฑ์ที่แก้แล้ว โหนดหาย = คำเตือน
  - [x] สร้าง activity โดยไม่มีเฉลย (ใช้ `_starter_workflow`) และไฟล์เป้าหมาย = ไฟล์ของบทที่ซ่อนจากผู้เรียน
  - [x] แก้เกณฑ์ = เพิ่ม `version` (Q77)
  - [x] เผยแพร่ไม่ได้ถ้ามีเกณฑ์ `source = answer` แต่ไม่มีเฉลย
  - [x] เทสต์ข้อมูลรั่ว: API ของผู้เรียนไม่มีไฟล์เป้าหมาย, `target_value`, `zero_at`/`full_at` และค่าของเฉลย (ย้อนโค้ดพิสูจน์ว่าเทสต์จับได้)
- ขึ้นกับ: T6 · ขนาด: M
- ข้อตัดสินใจ (4 ธ.ค. 2569): สร้างเกณฑ์จากโหนดผลลัพธ์สุดท้าย 1 ข้อต่อชนิดผล · เริ่มจากว่างแบ่งน้ำหนักเท่ากัน มีเกณฑ์อยู่แล้วข้อใหม่ได้ 0 · ยังไม่สร้างเกณฑ์กรอบวัตถุ (รอบสอง) · target_file ใช้กับ image/mask/align/bbox, number ใช้กับ count/higher/lower · Lab ไม่มีเฉลยเก็บ `no_answer` ใน `answer_workflow` · ไฟล์ที่ซ่อนแล้วไม่เปิดกลับเองเมื่อเลิกใช้เป็นเป้าหมาย
- ต้องตัดสินใจก่อน T9: เกณฑ์จำนวนแบบ custom ตีความ `full_at`/`zero_at` เป็น ±% (เกณฑ์เดิมแปลงเป็น full = ค่าเดิม, zero = 2 เท่า ซึ่ง spec ไม่ได้กำหนด)
- ยังไม่ได้ตรวจ: PostgreSQL จริง (ALTER ตรวจด้วย SQLite), เบราว์เซอร์จริง · slider น้ำหนักและช่องคลาดเคลื่อนเดิมบนเว็บไม่เปลี่ยนเกณฑ์ที่บันทึกแล้ว (T6c)

### [x] T6c UI: เกณฑ์ในหน้าออกแบบ Lab (แบบ A)
- เกณฑ์รับ
  - [x] แทน slider โครงสร้าง/ผลลัพธ์เดิมด้วยรายการเกณฑ์: ข้อความประโยคตาม spec, ตัววัดเป็นตัวเล็กใต้ข้อความ, ความเข้มงวด 3 ระดับ (ค่าเริ่มต้น ปกติ), slider น้ำหนักแสดงเมื่อมี > 1 เกณฑ์
  - [x] ส่วน "ขั้นสูง" ปิดไว้เป็นค่าเริ่มต้น: แก้ 0%/100% และแหล่งอ้างอิง แก้แล้วความเข้มงวดเป็น "กำหนดเอง"
  - [x] Lab ไม่มีเฉลย: ปุ่ม "อัปโหลดผลลัพธ์ที่ต้องการ" และ "กำหนดค่าขั้นต่ำ"
  - [x] ช่องช่วงคลาดเคลื่อนรายโหนดเดิมซ่อนด้วยค่าคงที่ ไม่ลบ
  - [x] ผู้เรียนเห็นชื่อเกณฑ์และน้ำหนักในแผงโจทย์
- ขึ้นกับ: T6b · ขนาด: M
- ข้อตัดสินใจ (4 ธ.ค. 2569): น้ำหนักเป็น slider อิสระต่อข้อ แสดงผลรวมและปิดปุ่มบันทึกเมื่อไม่ครบ 100 · เกณฑ์เดียวเป็น 100 เสมอ · แผงผู้เรียนไม่แสดงเกณฑ์น้ำหนัก 0 · แผงบนจอ < 768px สูงไม่เกิน 30% (เดิม 40%) · เว็บยังไม่ให้เพิ่มเกณฑ์กรอบวัตถุ (รอบสอง)
- ต้องตัดสินใจก่อน T9: เกณฑ์ `count` + `source=number` แสดงว่า "อย่างน้อย N" จึงต้องคิดแบบทิศเดียว · `zero_at`/`full_at` ของ `ratio` ใช้เป็นเท่าของค่าอ้างอิงในช่องขั้นสูง (spec ไม่ได้กำหนด)
- ยังไม่ได้ตรวจ: เบราว์เซอร์จริงกับ server จริง (ตรวจด้วย API จำลอง)

## ระยะ 3: ตรวจงานอัตโนมัติ

### [x] T7a ★ ตัวรันกราฟบน server: แกนกลางและโหนดที่ไม่ใช่ YOLO
- เกณฑ์รับ
  - [x] `server/workflow_runner.py`: `run_graph` topological sort, เรียก adapter ด้วย `out_root` แยกต่อการรันใต้ `outputs/private/`, ไม่เขียนตาราง `results`, คืน `NodeOutput` รายโหนด (path บนดิสก์และค่าที่ T9 ใช้)
  - [x] รองรับ image-input, sift, orb, bfmatcher, flannmatcher, homography-align, affine-align, otsu, snake, brisque, psnr, ssim · surf ได้ error ชัดเจน · save-* ข้าม · ชนิดอื่น error พร้อมชื่อโหนด
  - [x] input อ่านจากไฟล์ของบทเท่านั้น ตรวจสิทธิ์ของเจ้าของ workflow (`lesson_input_resolver`) ก่อน `materialize`
  - [x] timeout เช็กระหว่างโหนด ("เกินเวลา")
  - [x] กัน cache ของ feature ข้ามคน (out_root ต้องใหม่และว่าง) มีเทสต์ภาพชื่อซ้ำ
  - [x] กติกาจาก TypeScript ที่ใช้ใน T7a (พารามิเตอร์ FLANN, default ของ affine และ `nodeDefaults.json`, psnr/ssim ใช้ preview, ปฏิเสธ parent ที่ไม่ใช่ภาพ) พร้อมเทสต์
  - [x] เทสต์: SIFT→FLANN และ ORB→BF ได้ค่าตาม T0, กราฟวน, โหนดผิดพลาด, เกินเวลา, ลำดับ topological, ข้อมูลรั่ว (`tests/test_workflow_runner.py`)
- ข้อตัดสินใจ
  - โหนดใดผิดพลาด = ทั้งการรันล้ม (`WorkflowError`) ไม่คืนผลบางส่วน
  - FLANN: `cv2.setRNGSeed(0)` ก่อน match ทำให้ผลคงที่ (ทดลอง 200 รอบ) ผลบนหน้าเว็บยังแกว่งเหมือนเดิมเพราะไม่ได้ตั้ง seed ที่ router
  - กติกา `''` → 0 ของ `detection.tsx` เป็นของ YOLO ย้ายใน T7b
- ยังไม่ได้ตรวจ: รันหลายงานพร้อมกันจาก thread, affine/otsu/snake/quality ยังไม่ได้เทียบค่ากับหน้าเว็บ
- ผู้เรียก (T8/T9): สร้าง `out_root` ด้วย `new_run_dir()` และลบเองหลังเก็บผลที่ต้องการ

### [x] T7b ★ ตัวรันกราฟบน server: YOLO และ evaluation
- เกณฑ์รับ
  - [x] รองรับ multi-image-input, yolo-dataset, yolo-train, yolo-detect, yolo-gradcam, detection-evaluation, classification-evaluation (ครบทุกชนิดในกลุ่มที่เปิดอยู่)
  - [x] YOLO Train ไม่เทรน ใช้ model จาก `training_jobs` ที่ตรวจเจ้าของ บท และสถานะแล้ว (`training_job_resolver`) ส่วน mAP อ่านจาก `<run_dir>/results.csv`
  - [x] model จาก payload รับเฉพาะไฟล์ model ของบทที่เจ้าของเปิดได้ หรือใต้ `models/`
  - [x] ภาพของ dataset ผ่าน `resolve_input` ทุกภาพ และไฟล์ชนิด dataset (zip) ใช้เป็นภาพไม่ได้
  - [x] ย้ายกติกาการเลือก model, csv และ `''` → 0 มาเป็น Python พร้อมเทสต์
  - [x] เทสต์: Detect และ Grad-CAM ได้ค่าตาม T0, job/model ของคนอื่น
- ข้อตัดสินใจ
  - mAP: ใช้แถวสุดท้ายของ mAP50-95 (ถ้าไม่มีคอลัมน์ใช้ mAP50) อ่านไม่ได้ = ไม่มี `map` ใน metrics ไม่ error (T9 ให้ 0% พร้อมเหตุผล)
  - `yolo_adapter.allow_model` เปิดให้โหลดไฟล์เดียวที่ตัวรันตรวจแล้ว (model ของบทอยู่ใต้ `outputs/private/`) กติกาโฟลเดอร์ของ HTTP endpoint ไม่เปลี่ยน
  - Classification Evaluation จับกรอบด้วย id ของไฟล์บท: หน้าเว็บ (`evaluation.tsx` `imageAnnotations`) เทียบชื่อท้าย URL ซึ่งเป็น `file` ทุกไฟล์ จึงหยิบกรอบของภาพอื่นได้เมื่อภาพทดสอบไม่อยู่ใน dataset (ยังไม่ได้แก้หน้าเว็บ)
- หมายเหตุ แตก dataset zip: ทำเมื่อมีโหนดหรือผู้เรียกที่ใช้ไฟล์ dataset ของบท (เพดานจริงระหว่างแตก 2 GB / 20,000 ไฟล์ + กัน zip slip ตามผลตรวจ T1)
- ยังไม่ได้ตรวจ: รันบน GPU, หลายงานพร้อมกันจาก thread, model จากงานเทรนจริงผ่านหน้าเว็บ (เทสต์ใช้สำเนา `models/shapes-best.pt`), ไม่มีเพดานจำนวนภาพใน dataset หรือค่า class ใน y_true (endpoint เดิมก็ไม่มี)

### [x] T8 รันเฉลยและเก็บไฟล์จากผลรัน
- เกณฑ์รับ
  - [x] ~~(จาก T3) คัดลอกไฟล์ input ของเฉลยเข้า lesson_assets~~ ตัดออกตาม plan ข้อ 34: ตรวจแค่ว่าทุก input_refs ชี้ไฟล์ของบทที่ยังไม่ถูกลบก่อนรันเฉลย ถ้าไม่ใช่ reference_status = failed พร้อมเหตุผล
  - [x] รันเฉลยเฉพาะเมื่อมีเกณฑ์ `source = answer` (Lab ที่ไม่มีเฉลยหรือใช้แต่ไฟล์เป้าหมาย/ตัวเลขข้ามขั้นนี้)
  - [x] (จาก T7b) ส่ง `resolve_model` ให้ `run_graph`: เทรนโมเดลของเฉลยจริงครั้งเดียวผ่านกลไกงานเทรนเดิม (แถว `training_jobs` ของผู้ตั้งเฉลย) เวลาเทรนไม่นับใน timeout
  - [x] (จาก T7) ผลอ้างอิงย้ายเข้า `storage/reference/` ด้วย `store_bytes` แล้วลบ `out_root`
  - [x] เมื่อกำหนดหรืออัปเดตเฉลย เข้าคิว background thread เดียว (`server/reference_runner.py`) ผลผูกกับ `answer_fingerprint` ไม่ผูกกับ version; รีสตาร์ตแล้วงานค้างเข้าคิวใหม่
  - [x] สถานะในหน้าออกแบบ: "กำลังรันเฉลย" พร้อมไอคอนหมุน poll ทุก 3 วินาที, failed พร้อมเหตุผล
  - [x] ปุ่ม "เก็บเป็นไฟล์ของบท" (`POST /api/lessons/{id}/activity/reference/files`) สำหรับภาพ, mask, model; source=`answer_run`
  - [x] เทสต์: `tests/test_reference_runner.py` + `ui_checks_phase3` (ย้อนโค้ดแล้วเทสต์จับได้: สิทธิ์เก็บไฟล์ และผลอ้างอิงไม่ออกทาง `/static`/API ผู้เรียน)
- ขึ้นกับ: T7a, T7b · ขนาด: M
- ข้อตัดสินใจ
  - เกณฑ์ `structure` ไม่นับเป็น "ต้องใช้ผลเฉลย"
  - ผู้ตั้งเฉลยเก็บในคอลัมน์ใหม่ `lesson_activities.answer_set_by`
  - แถวเก่า (`answer_set_by` ว่าง) ไม่ถูกรันเอง แม้ตอน server เริ่ม: หน้าออกแบบแสดง "ยังไม่ได้รันเฉลย" ให้ผู้จัดการกด "รันเฉลย" (`POST .../activity/reference/run` รันในนามคนกด) หรือบันทึกเฉลยใหม่
  - เฉลยเทรนลงใน `outputs/private/runs/` ไม่เคยอยู่ใต้ `/static`; model ฐานต้องเป็นไฟล์ model ของบทหรือใต้ `models/`
  - เก็บ model ตรวจด้วย `torch_safe_load(safe_only=True)` ของ Ultralytics (`torch.load(weights_only=True)` เปล่าๆ เปิด checkpoint YOLO ไม่ได้)
  - timeout เมื่อไม่ตั้ง = 5 นาที จนกว่า T11 จะมีค่าของ admin
  - fingerprint รวมตำแหน่งโหนดใน answer_workflow: บันทึกเฉลยที่แค่ย้ายโหนดก็รันใหม่
- ยังไม่ได้ตรวจ: เทรนจริง (เทสต์จำลอง), PostgreSQL จริง (ALTER ตรวจด้วย SQLite), เบราว์เซอร์กับ server จริง, รันเฉลยพร้อมกับงานของผู้ใช้อื่นหลาย thread

### [x] T8b ผู้เรียนเลือก model จากไฟล์ของบท
- เกณฑ์รับ
  - [x] ถ้า activity ใช้ model จากไฟล์ของบท ผู้เรียนเลือกได้ในโหนด Detect/Grad-CAM/Evaluation (ทำผ่านโหนด Model Input ด้านล่าง)
- ขึ้นกับ: T8 · ขนาด: S

### [x] T8c โหนด Model Input (Q202–Q216)
- เกณฑ์รับ
  - [x] โหนด `model-input` หมวด Input ไม่มี input ส่ง output ชนิด model เข้า Detect, Grad-CAM, Detection/Classification Evaluation ทั้งใน Lab ปกติและในบท
  - [x] แหล่ง model: `models/`, `.pt` ที่อัปโหลดผ่าน `/api/upload` (`/static/uploads/<hex32>.pt`), ไฟล์ `.pt` ของบทที่ผู้ใช้มีสิทธิ์อ่าน ; ไฟล์ที่ผู้ใช้ส่งมาเปิดด้วย `torch_safe_load(safe_only=True)` ก่อนใช้ทุกครั้ง
  - [x] ผู้สอนอัปโหลด `.pt` เป็นไฟล์ของบทได้ (ตรวจแบบเดียวกันตอนอัปโหลด) ; ไม่แก้ `/api/upload` และ `checked_upload_extension`
  - [x] เทสต์: pickle ที่มีโค้ดถูกปฏิเสธและโค้ดไม่รัน, path นอก/`..`/alias/`.pth`, asset บทอื่น/ซ่อน, งานเทรนของคนอื่น
- ข้อตัดสินใจ
  - ผู้เรียนใช้ model ที่อัปโหลดเองตอนส่งงานได้ (Q213) ผู้สอนคุมผ่านเกณฑ์
  - ไม่แก้ Official Template (Q215)
  - ข้อตัดสินใจ (Q217): เจ้าของไฟล์ใน uploads/ เก็บเป็น backlog (uuid 128 บิต เดาไม่ได้)
- ยังไม่ได้ตรวจ
  - ไฟล์ใน `uploads/` ไม่มีเจ้าของ: ใครรู้ uuid ก็ใช้ model ของคนอื่นได้ ถ้าต้องกันต้องเพิ่มตารางเจ้าของไฟล์
  - ยังไม่ได้ลองกับ server จริง/เบราว์เซอร์จริง (ทดสอบด้วย pytest และ ui_checks แบบ mock)

### [x] T9a ★ คิวตรวจและ submissions
- เกณฑ์รับ
  - [x] model `Submission` ตาม plan (มี `activity_id`) และ endpoint `POST /api/lessons/{id}/submissions` ซึ่งส่งได้เมื่อ:
    - เป็นผู้ลงทะเบียน active
    - คอร์สไม่ใช่ Archived
    - เฉลยรันเสร็จแล้ว (เฉพาะเมื่อมีเกณฑ์อ้างอิงเฉลย)
  - [x] ใช้ workflow จาก draft ล่าสุดของ server (ไม่รับ workflow จากเบราว์เซอร์ตรงๆ) แทนโหนด locked ด้วยค่าเฉลยและตัดโหนดที่ซ่อน
  - [x] คิดคะแนนโครงสร้างทันทีตอนรับงาน (เฉพาะเมื่อเกณฑ์โครงสร้างมีน้ำหนัก > 0) แล้วเข้าคิว
  - [x] คิว:
    - เก็บใน DB และรันพร้อมกัน N งาน (`GRADING_SLOTS = 4`, T11 ย้ายไป settings) แต่ละงานใน process แยก
    - `GET /api/submissions/{id}` คืนสถานะและ `queue_ahead_rounds = ceil(ลำดับที่รอ / N)`
    - ตอน server เริ่ม ให้คืนงานที่ค้าง running เป็น queued
  - [x] ตรวจไม่สำเร็จ: สถานะ `failed` พร้อม failure_reason ตามข้อ 13 และคะแนนโครงสร้างยังอยู่
  - [x] `GET /api/lessons/{id}/submissions` (ผู้จัดการ), `PATCH /api/submissions/{id}/score` และ `POST /api/lessons/{id}/submissions/regrade`
  - [x] audit: `submission.create`, `submission.score_override` และ `activity.regrade`
  - [x] ผู้เรียนได้ feedback แบบกรอง (ไม่มีค่าเฉลย ค่าเป้าหมาย ตัวเลขเกณฑ์ หรือชนิดโหนดที่ซ่อน)
  - [x] draft เก็บ `training_progress.job_id` ของ YOLO Train (เฉพาะค่านี้ ไม่อยู่ในเฉลย)
  - [x] เทสต์: 10 งานรันไม่เกิน N + queue_ahead_rounds, เกินเวลา process ถูก terminate, เห็นเฉพาะงานตัวเอง, คะแนนดีที่สุด, Archived, รีสตาร์ต, โหนด locked, feedback ไม่มีค่าอ้างอิง, job_id
- ข้อตัดสินใจ (ให้ทบทวน):
  - ตรวจใหม่: อัปเดตเฉพาะโหนด locked ตามเฉลยปัจจุบัน ไม่ตัดโหนดของผู้เรียน · ถ้าตรวจใหม่แล้ว failed คะแนนเดิมยังอยู่
  - คะแนนดีที่สุดคิดรายครั้ง: คะแนนที่แก้แทนเฉพาะครั้งนั้น
  - ผู้เรียนได้ `raw` (ค่าที่วัดจากงานของตัวเอง) และคำเตือนเฉพาะเรื่องปรับขนาด
  - ตารางใหม่สร้างด้วย `create_all` จึงไม่มี `_ensure_*`
- ยังไม่ได้ตรวจ: PostgreSQL จริง, restart server จริง, ตรวจ YOLO ที่เทรนจริงใน process แยก, หน่วยความจำเมื่อมี 4 process พร้อมกัน, เบราว์เซอร์จริง
- สำหรับ T10: ยังไม่มี endpoint ให้ผู้เรียนดึงประวัติงานของตัวเอง · ไม่จำกัดจำนวนงานค้างคิวต่อคน · draft ที่บันทึกก่อนรอบนี้ไม่มี job_id (ต้องเทรนใหม่)

### [x] T9b ★ การคิดคะแนนตามเกณฑ์ (`server/grading.py`)
- เกณฑ์รับ
  - [x] คิดคะแนน:
    - ~~% โครงสร้าง + % ผลลัพธ์รายโหนด + SSIM~~ แทนด้วยการคิดตามเกณฑ์ (`tasks/lab-grading-spec.md` "ขั้นตอนตรวจ" และ "กติกาย่อย"): หาโหนดชนิดผลตรงกัน ใช้ตัวที่ดีที่สุด, PSNR/SSIM, IoU, ระยะคลาดมุมภาพ, ทิศเดียว, ±%, แปลงสองจุด และรวมถ่วงน้ำหนัก
    - ผลรายเกณฑ์ (ค่าดิบ, %, เหตุผล) เก็บใน `submissions.feedback`
    - คะแนนจากช่วงที่ผู้สอนตั้ง หรือค่าเริ่มต้น 85→10, 70→8, 50→5
    - ผลตอบกลับให้ผู้เรียนเป็นคำแนะนำทั่วไปเท่านั้น (ข้อ 15)
  - [x] เทสต์:
    - คิด % จากเฉลยกับตัวเอง = 100 (ทุกตัววัด รวม PSNR ∞)
    - ภาพขนาดไม่เท่ากันถูกปรับขนาด + คำเตือน, matrix singular = 0%, ไม่มีโหนดชนิดผลตรง = 0% พร้อมเหตุผล
    - ตัวอย่างใน spec (70% + 100% น้ำหนัก 70/30 = 79% → 8/10)
    - เฉลยกับกราฟว่าง = 0
    - ช่วงคะแนนขอบ (85.0 ได้ 10)
- ขึ้นกับ: T8

### [ ] T10 UI: ส่งงาน ผลตรวจ และหน้างานของผู้สอน (แยก T10a ผู้เรียน, T10b ผู้สอน)
- [x] T10a ผู้เรียน (ตัดสินใจ: ส่งซ้ำไม่ได้ระหว่างรอผล · draft เก่าต้องเลือกก่อนส่ง · ยังไม่ได้ลองกับ server จริง)
- [x] T10b ผู้สอน: หน้างานที่ส่ง และ `/submissions` ต่อข้อมูลจริง (Q225: `GET /api/submissions?side=mine|teaching`) · ค่าอ้างอิงของผลรันเฉลยไม่มีใน API จึงไม่แสดง
  - ตัดสินใจ: ฝั่งผู้เรียนเห็นเฉพาะคอร์สที่ยังลงทะเบียน · คลิกแถวของผู้เรียนไปหน้าบทเรียน · หน้า mockup เดิมและแท็บ Grades ปิดด้วย `SHOW_MOCKUP_VIEWS`
  - ยังไม่ได้ตรวจ: ลองกับ server และฐานจริง · ภาพหน้าจอ 1440/375 · ยังไม่มีการแบ่งหน้า
- ข้อตัดสินใจของผู้ใช้: หน้า /submissions รวมข้ามคอร์สต้องมี endpoint รวม (ของตัวเอง / ของคอร์สที่สอน) ทำแล้ว
- เกณฑ์รับ
  - [x] ผู้เรียน: ปุ่ม "ส่งงาน" ในแผนโจทย์มี confirm ระหว่างรอแสดง "กำลังตรวจ" พร้อมไอคอนหมุน หรือ "รอคิวตรวจเหลืออีก K คิว" (poll ทุก 3 วินาที)
  - [x] ผลที่แสดง: รายเกณฑ์เป็นข้อความ + % + แถบสี (เขียว ≥ 85, เหลือง ≥ 50, แดง < 50), รวม % → คะแนน/เต็ม, ค่าดิบใน "ดูรายละเอียด" · โครงสร้าง % แสดงทันทีเฉพาะเมื่อน้ำหนัก > 0
  - [x] ถ้าล้มเหลว แสดง "ตรวจไม่สำเร็จ กรุณาส่งใหม่อีกครั้ง" พร้อมเหตุผล
  - [x] มีประวัติการส่ง และป้าย "คะแนนดีที่สุด"
  - [x] ผู้สอน: ใน `/teach/:id` ทุกบทที่มี Lab มีปุ่ม "งานที่ส่ง" ที่แสดงตาราง (ผู้เรียน, คะแนนดีที่สุด, จำนวนครั้ง, ส่งล่าสุด) เปิดดู workflow แบบอ่านอย่างเดียว ผลรายโหนด และคะแนนอัตโนมัติได้ มีปุ่ม "แก้คะแนน" (ต้องกรอกเหตุผล) และ "ตรวจใหม่ทั้งหมด" (confirm)
  - [ ] หน้า `/submissions` เดิมของผู้เรียนและผู้สอน ให้ต่อข้อมูลจริงเฉพาะส่วนที่ตรงกับข้อมูลใหม่ ส่วนที่ยังไม่มีข้อมูล (rubric เดิม) ให้คงสถานะว่าง
- ตรวจ:
  - ผู้เรียน 2 คนส่งงาน → เห็นสถานะคิว → ได้ผล → ส่งใหม่แล้วคะแนนดีขึ้นและป้ายย้าย
  - ผู้สอนแก้คะแนนแล้วผู้เรียนเห็นคะแนนใหม่
  - จำลองเกินเวลาแล้วเห็นข้อความล้มเหลว
- ขึ้นกับ: T9 · ขนาด: L (แยก T10a ฝั่งผู้เรียน และ T10b ฝั่งผู้สอน)

### จุดตรวจ 3
- [x] `CHECK PASS`, tsc และสคริปต์ UI ผ่าน และผ่าน uvicorn/vite จริงด้วยบทที่มี ORB และบทที่มี YOLO Train
  - 2026-12-14 บน lesson-lab b2d8eb81: CHECK PASS (pytest ผ่าน 1148 ล้ม 15 ตามเส้นฐาน, node test 27/27), tsc ผ่าน · ui_checks รันแยก branch (T10b 370/370, Q226 368/368) ยังไม่ได้รันบนโค้ดที่รวมแล้ว
  - ตรวจใน Chrome กับ :8000 และ `viper_db` (ผู้ใช้อนุญาต) คอร์ส 6: เพิ่มบท 12 (ORB + BFMatcher + Homography) และบท 13 (Shapes YOLO Train)
    - บท 12: Loma ส่งแบบไม่มี Homography ได้ 0/10 พร้อมเหตุผล แล้วส่งครบได้ 10/10 ป้ายคะแนนดีที่สุดย้ายไปครั้งที่ 2
    - บท 13: ส่งก่อนเทรนถูกกัน "ยังไม่มีโมเดลที่เทรนสำเร็จ" · เทรน 30 epoch แล้วส่งได้ 10/10
    - Kritchai: `/submissions` และหน้างานที่ส่งของบทเปิดได้ · แก้คะแนนครั้งที่ 2 ของบท 12 เป็น 9 แล้ว Loma เห็น 9/10
  - ยังไม่ได้ตรวจ: ผู้เรียนคนที่ 2 (ในฐานจริงมีผู้เรียนแค่ Loma) · ตรวจเกินเวลา · Model Input กับ .pt ที่ไม่ใช่ YOLO บน :8000 (ตรวจบน `viper_course_tmp` แล้ว)
- [x] **ให้ผู้ใช้ลองส่งงานจริงก่อนเริ่ม T11** (Claude ลองให้โดยผู้ใช้ดูอยู่ ผู้ใช้ยืนยัน 2026-12-14)

## ระยะ 4: ตั้งค่าระบบ ถังขยะ และ Publish

### [x] T11 หน้าตั้งค่าระบบของ admin
- เกณฑ์รับ
  - [x] ตาราง `platform_settings` และ endpoint `GET/PATCH /api/admin/settings` (เฉพาะ admin) มี 3 ค่า:
    - `trash_retention_days` 7–30 ค่าเริ่มต้น 30
    - `grading_timeout_minutes` 1–30 ค่าเริ่มต้น 5
    - `grading_concurrency` 1–8 ค่าเริ่มต้น 4
  - [x] บันทึก audit `settings.update` พร้อม {from, to} ค่าที่อยู่นอกช่วงได้ 422
  - [x] คิวตรวจและงานลบถาวรอ่านค่าจาก settings ณ เวลาที่ทำงาน (ไม่ cache ถาวร) (งานลบถาวรยังไม่มี ทำใน T12)
  - [x] ส่วน "ตั้งค่าระบบ" ใน AdminDashboard มีช่องเลขพร้อมช่วงค่า ปุ่มบันทึก และ toast
- ขึ้นกับ: T10 · ขนาด: M
- ข้อตัดสินใจ: Q228 เวลาของ admin ใช้เมื่อ Lab ไม่ตั้งเอง ไม่ใช่เพดาน · Q229 จำนวนตรวจพร้อมกันมีผลโดยไม่รีสตาร์ต งานที่ตรวจอยู่ทำจนจบ (pool 8) · Q230 ระยะถังขยะเก็บไว้ก่อน ใช้ใน T12 · Q231 ตาราง `platform_settings` สร้างด้วย create_all ไม่มีแถว = ค่าเริ่มต้น
- ยังไม่ได้ตรวจ: PostgreSQL จริง (เทสต์ใช้ SQLite), เบราว์เซอร์กับ server จริง (ui_checks แบบ mock), ปรับจำนวนพร้อมกันระหว่างตรวจด้วย process จริง
- ยังไม่ทำ: ป้าย audit `settings.update` (อยู่ใน T13)
- D2 (Q263–Q267) เพิ่ม 9 ค่าใน `SETTINGS` แบ่ง 3 กลุ่มในกล่อง: `yolo_train_concurrency` `reference_concurrency` (1–4, 1), `train_epochs_max` `train_image_size_max` `train_batch_max` (300/1280/128), `upload_file_mb` `lesson_file_mb` `lesson_dataset_mb` `template_cover_mb` (200/20/200/5 ช่วง 1–1024)
  - [x] ค่าเริ่มต้นเท่าค่าเดิมในโค้ด จำนวนพร้อมกันใช้ `server/slots.py` (pool เท่าค่าสูงสุด จำกัดตอนเริ่มงาน เรียงตามลำดับส่ง) เพิ่ม `GET /api/upload-limits` ให้หน้าเว็บเตือนขนาดตามค่าตั้ง
  - ยังไม่ได้ตรวจ: เบราว์เซอร์กับ server จริง, เทรน YOLO จริง 2 งานพร้อมกัน, อัปโหลดไฟล์ใหญ่ผ่าน Caddy (จำกัด body 1100 MiB)

### [x] T12 ★ ถังขยะและการลบถาวร
- เกณฑ์รับ
  - [x] (จาก T0b) ไฟล์ปกใน `storage/template_covers/` ที่ไม่มีแถว `templates.cover_key` อ้างถึงแล้ว (เกิดจากการเปลี่ยนปก) ให้ลบถาวรตามอายุเดียวกับถังขยะ ใน T0b คงไว้ทุกไฟล์
  - [x] `GET /api/admin/trash` แสดงคอร์ส บท และ Lab ที่ลบ พร้อมผู้ลบ เหตุผล วันที่ลบ และ `days_left` (รวมคอร์สที่ลบจากระบบเดิม)
  - [x] `POST /api/admin/trash/{kind}/{id}/restore` กู้คืนพร้อมของที่ลบไปพร้อมกัน เช่น กู้คอร์สแล้วได้บท Lab ไฟล์และงานที่ส่งคืน
    - ถ้ารหัสคอร์สชนกับคอร์สที่ใช้งานอยู่ ตอบ 409 พร้อมข้อความ
  - [x] งานลบถาวรทำตอน server เริ่มและทุก 24 ชั่วโมง:
    - ลบเฉพาะแถวที่ `deleted_at < now - trash_retention_days` พร้อมไฟล์บนดิสก์
    - บันทึก audit `trash.purge` ทุกแถว
    - ทำงานซ้ำแล้วไม่ error
  - [x] หน้า "ถังขยะ" สำหรับ admin มีเมนูพร้อมป้ายจำนวน แสดงรายการ "เหลืออีก N วัน" และปุ่มกู้คืน (confirm)
  - [x] เทสต์:
    - ขอบเวลา (ลบเมื่อ 29 วัน 23 ชม. ยังอยู่ และ 30 วัน 1 นาทีถูกลบ)
    - ไฟล์บนดิสก์หายหลัง purge
    - กู้คืนแล้วผู้เรียนเห็นคอร์สและคะแนนเดิม
    - คนที่ไม่ใช่ admin ได้ 403
- ขึ้นกับ: T11 · ขนาด: L (แยก T12a backend และ T12b UI)
- ข้อตัดสินใจ: Q232 หน้าถังขยะมีเฉพาะคอร์ส บท Lab · ไฟล์ของบท งานที่ส่ง Template และปกที่ไม่มีใครอ้าง ลบถาวรอย่างเดียว · Q233 ผู้ลบและเหตุผลมาจาก AuditLog ไม่พบ = "ไม่ทราบ" · Q234 กู้คอร์สกู้เฉพาะของที่ `deleted_at` ตรงกัน, กู้ลูกที่แม่ยังถูกลบ = 409, บทที่กู้ไปต่อท้าย · Q235 `TRASH_PURGE_ENABLED = False` จนผู้ใช้เปิดเอง · Q236 เมนูและหน้า `/admin/trash`
- เพิ่มระหว่างทำ: Template Official ที่ถูกลบไม่ลบถาวร (แถวกัน seed สร้างใหม่) · กู้ Lab ของบทที่มี Lab ใหม่แล้ว = 409 · อายุปกที่ไม่มีใครอ้างนับจากเวลาไฟล์ (เปลี่ยนปกแล้วแตะเวลาไฟล์เก่า) ปกที่ถูกเปลี่ยนก่อนงานนี้นับจากวันอัปโหลด
- ยังไม่ได้ตรวจ: PostgreSQL จริง (เทสต์ใช้ SQLite ที่ไม่บังคับ FK), เบราว์เซอร์กับ server จริง (ui_checks แบบ mock), รอบ 24 ชม. จริง, `ui_checks.py` ส่วน Lab (ค้างรอโหนดทั้งก่อนและหลังแก้)
- ยังไม่ทำ: ป้าย audit `trash.*` (อยู่ใน T13)
- ก่อนเปิด `TRASH_PURGE_ENABLED`: `storage/` ต้องเป็นของฐานเดียวกับที่รัน server ไม่อย่างนั้นปกของฐานอื่นจะถูกนับว่าไม่มีใครอ้าง
- [x] Q244–Q247 (15 ธ.ค.) ปุ่ม "ลบถาวร" รายแถวและ "ลบถาวรที่เลือก (N)" พร้อมกล่องสรุป (`/preview`, `/purge` ครั้งละไม่เกิน 200, ลบใน transaction เดียว) · เปิด `TRASH_PURGE_ENABLED = True`
  - ยังไม่ได้ตรวจ: PostgreSQL จริง (FK), server จริงในเบราว์เซอร์, ภาพหน้าจอธีมมืด, ลบระหว่างที่งานตรวจของบทนั้นกำลังรัน
  - ระวัง: เปิดสวิตช์แล้ว backend ทดสอบต้องตั้ง `VIPER_STORAGE_DIR` เป็นโฟลเดอร์ชั่วคราวเสมอ
- [x] Q248 เปลี่ยนเกณฑ์ (จาก T0b) เรื่องไฟล์ปก: การลบอัตโนมัติลบเฉพาะของที่เคยเข้าถังขยะ ปกที่ไม่มี Template อ้างถึงไม่ถูกกวาดแล้ว (`PURGE_ORPHAN_COVERS = False` โค้ดยังอยู่) ปกของ Template ที่ลบและครบอายุยังลบตามเดิม

### [x] T13 เงื่อนไข Publish ป้าย audit parity และตรวจรวม
- เกณฑ์รับ
  - [x] เปิด `PUBLISH_REQUIRES_LAB = True` แล้วเขียน `_publish_blockers` ใหม่ตามข้อ 18 พร้อมข้อความไทยของแต่ละ blocker เช่น "ต้องมีอย่างน้อย 1 บทที่มีงาน Lab ครบ" และ "บท X: เฉลยยังรันไม่เสร็จ"
  - [x] คำเตือนของคอร์ส Published ที่ไม่ผ่านเงื่อนไขแล้วยังทำงาน
  - [x] ป้าย audit ใหม่ทั้งหมดใน `actionLabels` และหมวดใน `auditCategories.ts`:
    - `lesson_asset.*`, `activity.*` และ `submission.*` อยู่หมวด Course
    - `settings.update` และ `trash.*` อยู่หมวดใหม่หรือหมวดที่เหมาะสม (ถ้าต้องสร้างหมวดใหม่ ให้ถามก่อน)
  - [x] ปรับ parity แถว P-07, P-08, P-12, P-14..P-21 ที่เกี่ยวข้อง
  - [x] ตรวจรวมทุกบทบาทผ่าน uvicorn และ vite จริง แล้วสรุปรายการ endpoint ทั้งหมด
- ขึ้นกับ: T12 · ขนาด: M
- ข้อตัดสิน (14 ธ.ค. 2569)
  - Q237 Lab ครบ = มีเฉลย, เฉลยรันเสร็จ, โจทย์ไม่ว่าง, โหนดซ่อนอยู่ในคลัง (เฉพาะเมื่อจำกัดคลัง) ; ต้องมีอย่างน้อย 1 บท · Lab ที่ไม่มีอะไรต้องรัน (ตรวจโครงสร้าง/ตัวเลข/ไฟล์เป้าหมาย) นับว่ารันเสร็จ (การตีความ Q237 ของคำว่า "เฉลยรันเสร็จแล้ว" session ควบคุมยืนยันแล้ว ; เทสต์ `test_a_lab_with_nothing_to_run_counts_without_a_run`)
  - Q242 "มีโจทย์" = โจทย์ของ Lab หรือเนื้อหาของบท อย่างใดอย่างหนึ่งมีข้อความ ; ขึ้น "ยังไม่มีโจทย์" เมื่อว่างทั้งคู่
  - Q243 ข้อความรายบทใส่ชื่อบทในเครื่องหมายคำพูด `บท "ชื่อ": …`
  - Q238 ไม่ถอด Publish อัตโนมัติ ใช้คำเตือนเดิมใน TeachPage
  - Q239 หมวดใหม่ "ระบบ" (`settings.*`, `trash.*`) ; `lesson_asset/activity/submission` และ `draft.save`, `answer_template.save` อยู่ Course
  - Q240 แก้เฉพาะ `tasks/parity.md` ; backlog: P-16, P-19, P-20, P-21
  - Q241 ผลอยู่ใน `tasks/endpoints.md` : ไม่พบสิทธิ์ผิดหรือข้อมูลรั่ว
- ยังไม่ได้ตรวจ
  - ตรวจในเบราว์เซอร์จริงและภาพหน้าจอ
  - ~~`ui_checks.py` ผ่าน 11 ข้อแรกแล้ว timeout ที่หน้า Lab~~ แก้แล้ว (84881eac): ข้อมูลตั้งต้นไม่มีเจ้าของแท็บ (Q201) LabPage จึงล้างแท็บ ตอนนี้ผ่าน 20/20
  - สิทธิ์เจ้าของงานเทรน (`train/jobs`) และการประมวลผลที่รันจริง ตรวจด้วย unit test เท่านั้น
  - `parity_screenshots.py --check` รันใน worktree ไม่ได้ (ไม่มี `outputs/viper-learning-v2`)
- ตรวจรวมหลัง merge (14 ธ.ค.): check.sh PASS (BE 1190/ล้ม 15 เดิม), tsc, ui_checks_phase3 392/392, ui_checks.py 20/20, API ทุกบทบาท (101–105 + ไม่ล็อกอิน) ถูกต้อง, Chrome บน tmp: Platform Logs หมวดระบบ, ถังขยะ (สว่าง 1440), หน้าคอร์สผู้สอนที่ Publish ไม่ได้ (มืด) · ยังไม่ได้ดูในเบราว์เซอร์ที่ 375 (Chrome ย่อไม่ได้ ใช้ผล ui_checks_phase3 แทน)
- `viper_course_tmp` มีคอร์ส/Template ชื่อ "T13 audit" ค้างจากการตรวจ งานที่ส่งค้างคิวของคอร์สเหล่านั้นตรวจล้มเพราะไฟล์ชั่วคราวถูกลบแล้ว

### จุดตรวจสุดท้าย
- [x] `CHECK PASS` และสคริปต์ UI ผ่าน (15 ธ.ค.: BE 1190, ui_checks_phase3 392/392, ui_checks.py 20/20)
- [x] รายงาน endpoint (`tasks/endpoints.md`), เทสต์ และสิ่งที่ยังไม่ได้ตรวจ
- [x] สำรองฐานจริงก่อน merge (ทุก merge ของ T11–T13, T12c, Q249)
- ตรวจบน viper_db ผ่าน Chrome ตามที่ผู้ใช้สั่ง (15 ธ.ค.): :8000 ใช้โค้ดใหม่ · Kritchai (admin): ตั้งค่าระบบ 30/5/4 บันทึกได้และขึ้น toast, ถังขยะ 5 รายการ เลือก 2 รายการแล้วกล่องสรุปขึ้น (กดยกเลิก ไม่ได้ลบ), Platform Logs หมวดระบบมี trash.restore, คอร์ส "Test1"/"ก" ที่ Published แต่ไม่มี Lab ครบขึ้นคำเตือน ส่วน "[ทดสอบ] ระบบตรวจงาน" ไม่มี, ยังไม่มีการลบถาวรอัตโนมัติ (ไม่มีของเกิน 30 วัน) · Loma (ผู้เรียน): ไม่มีเมนูถังขยะ/Users, `/admin/trash` ขึ้น "สำหรับผู้ดูแลเท่านั้น", API settings/trash/preview ได้ 403, ไม่เห็น publish_blockers
- [x] ผู้ใช้ดูของจริงแล้วอนุมัติ (15 ธ.ค. 2569 จากผลตรวจบน viper_db ข้างล่าง)
- [ ] ห้าม push/merge จนกว่าผู้ใช้จะสั่ง

#### แก้หลังจุดตรวจ 2: พรีวิวเฉลย + คลังของผู้เรียนใช้ได้ทุกโหนด
- **พรีวิวเฉลย (`AnswerPreview.tsx`):** ต้นเหตุคือโหนดพรีวิวไม่มี `<Handle>` จึงวาดเส้นไม่ได้ เพิ่ม handle ซ้าย (target) / ขวา (source) แบบ `isConnectable={false}`, ทิ้ง sourceHandle/targetHandle เดิม, ใช้ `defaultEdgeOptions` (smoothstep + ลูกศร) เหมือน Lab, การ์ดพื้นมืดมีหัวชื่อสีตามกลุ่ม (ค่าเดียวกับพาเลตของคลัง) ขอบสีกลุ่ม มุมโค้ง กว้าง 200px, สถานะซ่อน opacity 0.55 และเส้นที่ต่อโหนดซ่อนเป็นเส้นประ, `fitView` padding 0.25 · ไม่ใช้ component ของโหนดจริง คลิก/Enter/ปุ่มซ่อน-แสดงทั้งหมดทำงานเดิม
- **คลังใช้ได้ทุกโหนด:** `LESSON_LIBRARY_RESTRICTED = False` + `_allowed_types()` ใช้ที่ `_warnings`, learner view, manager view, การตรวจ draft PUT (กรณีเปิดจำกัดคืนค่า `activity.allowed_node_types` เดิม) · หน้าออกแบบซ่อนส่วนคลังด้วย `SHOW_LESSON_LIBRARY_PICKER = false` แสดง "ผู้เรียนเพิ่มโหนดได้ทุกชนิดใน Lab" และไม่ส่ง allowed_node_types ใน PUT · เทสต์เดิมที่พึ่งคลังจำกัดตั้ง `LESSON_LIBRARY_RESTRICTED = True` (autouse ใน `test_lesson_activities.py`, ต่อเทสต์ใน `test_lesson_drafts.py`) เพิ่ม `test_by_default_every_node_type_is_open_to_the_learner` · ui_checks: เช็กคลัง/คำเตือนของ T4 อ่านค่าคงที่จากซอร์สแล้วรันเฉพาะเมื่อเปิดกลับ ไม่งั้นเช็กว่าส่วนคลังไม่แสดง (ui_checks_phase3 = 130)
- **เบราว์เซอร์จริง (uvicorn :8010 ไม่ --reload + vite :5174 ผ่านไฟล์ config ชั่วคราวที่ลบแล้ว, ฐาน `viper_course_tmp`, ไม่แตะ :8000):** พรีวิวเฉลย 5 โหนด+5 เส้น (`.react-flow__edge` = 5, ลูกศร 5) สีหัว/ขอบตรงกลุ่ม (Input teal, SIFT green, FLANN orange, Homography purple) คลิก/Enter วนสถานะได้ โหนดซ่อน opacity 0.55 เส้นประ 1 เส้น (ต่อ Homography ที่ซ่อน) ซ่อนทั้งหมด → ประ 5 / แสดงทั้งหมด → 0 ไม่มีส่วนคลังในหน้าออกแบบ ไม่มี scroll แนวนอนที่ 1440/375 · ผู้เรียนเห็นคลังครบ 9 กลุ่ม 22 โหนด เพิ่ม BFMatcher ได้ PUT draft 200 และ draft มี bfmatcher · manager view `allowed_node_types` 22 `warnings` []

#### แก้: ผู้สอนเปลี่ยนสถานะโหนดแล้ว draft ของผู้เรียนไม่เปลี่ยนตาม
- **ต้นเหตุ:** (1) GET draft คืนค่าที่เก็บไว้ ไม่ปรับตาม `node_states` ปัจจุบัน (2) โหนดเฉลยที่เพิ่งกลายเป็น hidden ถูกนับเป็นโหนดของผู้เรียนเองและผ่านเพราะคลังใช้ได้ทุกชนิด (3) การแก้สถานะไม่เพิ่ม `activity.version` (ตั้งใจ) แถบเวอร์ชันจึงไม่ขึ้น (4) `draftSignature` ไม่รวม `lesson_state` และแท็บ lesson ที่ค้างอยู่ไม่ถูกเทียบกับ server ตอนกลับเข้า /lab
- **server:** `_reconcile_draft()` ฟังก์ชันเดียวใช้ทั้ง GET (ปรับเฉพาะ response ไม่เขียน DB) และ PUT (เก็บผลที่ปรับ): โหนดเฉลยที่ซ่อนแล้วถูกตัดพร้อมเส้นเชื่อม · locked แทนด้วยค่าเฉลยและเติมกลับ · editable ตั้ง `lesson_state` และคงค่าของผู้เรียน · โหนดของผู้เรียนเองคงไว้ · เส้นของโหนดที่เพิ่งแสดงเติมจาก starter · `DraftView.adjusted` · PUT ที่ยังส่งโหนดที่ซ่อนแล้วมาไม่ใช่ 422 (ตัดทิ้งแล้วตอบ adjusted)
- **ต่างจากที่สั่งเล็กน้อย (editable ที่หายไป):** ไม่เติมกลับทุกครั้ง เพราะจะทำให้โหนด editable ที่ผู้เรียนลบเองกลับมาทุก GET จึงเก็บ `shown_ids` (โหนดเฉลยที่แสดงอยู่ตอนบันทึกล่าสุด) ไว้ในตัว draft (server-only ไม่ส่งออก) เติมเฉพาะโหนดที่เพิ่งกลายเป็นแสดง (hidden→editable) ส่วน draft เก่าที่ไม่มี `shown_ids` จะไม่เติม editable ที่หาย (locked ยังเติมเสมอ)
- **client:** `draftSignature` รวม `lesson_state` · เมื่อแท็บ lesson ถูกใช้งาน (เข้า /lab, สลับแท็บ, หน้าต่างกลับมา focus, ครั้งแรกที่ editor mount) flush ที่ค้างแล้ว GET draft ถ้าต่างแทนโหนด/เส้นด้วยของ server (โหนดที่ id เดิมและข้อมูลเท่าเดิมคงตัวเดิม ผลรันอยู่) และ PUT ผลที่ปรับกลับ · `adjusted` → ข้อความ "ผู้สอนปรับการแสดงโหนดของ Lab นี้แล้ว" ในแผง (ค้างจนออกจาก /lab) · answer/preview ไม่เกี่ยว · ถ้าไม่มีแถว draft ใน server (ผู้เรียนยังไม่เคยบันทึก) canvas ยังเปลี่ยนตาม starter แต่ไม่มีข้อความ เพราะไม่มีของเดิมให้ "ปรับ"
- **เทสต์:** server +6 (`test_lesson_drafts.py` 29): locked→hidden (ไม่มีโหนด เส้น และ url/ชื่อไฟล์ของเฉลยใน response), locked→editable (แก้ params แล้วเก็บค่าผู้เรียน), hidden→locked (โหนดใหม่+เส้น), hidden→editable และ editable ที่ลบเองไม่กลับมา, GET ไม่เขียน DB, PUT โหนดที่ซ่อนแล้วไม่ error · ย้อนการตัดโหนดซ่อนชั่วคราว → `test_locked_to_hidden_…` ล้ม 1 แล้วคืนโค้ด · ui_checks_phase3 147/147 (+10) · check.sh PASS (BE 770) · ui_checks 19/19 (ข้าม 1), touch 19/19
- **เบราว์เซอร์จริง (uvicorn :8010 + vite :5174 ชั่วคราว ต่อ `viper_course_tmp` ไม่แตะ :8000):** ผู้สอนตั้ง image-input ล็อก → ผู้เรียนเห็นกุญแจและปุ่มเลือกไฟล์ถูกปิด → ผู้เรียนบันทึก draft จริง → ผู้สอนเปลี่ยนเป็นแก้ได้ → ผู้เรียนกดเมนู Lab กลับเข้ามา กุญแจหาย ปุ่มเลือกไฟล์ใช้ได้ มี notice → ผู้สอนเปลี่ยนเป็นซ่อน → กลับเข้ามาโหนดหายพร้อม notice และ draft ใน server ไม่มี id โหนดนั้น


## ข้อเสนออาจารย์: slider น้ำหนัก, ซ่อนเวลา/ระดับ

- [x] น้ำหนักการให้คะแนนเป็น slider ตัวเดียว (0–100 step 5, ผลลัพธ์ = 100 − โครงสร้าง) ส่ง `{structure, result}` เหมือนเดิม ไม่แก้ server
- [x] `SHOW_LESSON_MINUTES_LEVEL = false` ซ่อนเวลา/ระดับ 5 จุด (TeachPage ฟอร์ม+รายการ, CoursesPage รายการ+Badge) บันทึกยังส่งค่าเดิมกลับ
- [x] ui_checks_phase3: เลื่อน slider แทนกรอกช่อง (PUT ยังส่งเฉพาะ weights) และเพิ่ม check ไม่มี "นาที"/ระดับในรายการบท
- ผลตรวจ: `npx tsc -b` ผ่าน · ui_checks_phase3 152/152
- ยังไม่ได้ตรวจ: เบราว์เซอร์จริง · `ui_checks.py`/`ui_checks_touch.py` (ไม่ได้แตะ)
- ข้อสังเกต: เช็ก "น้ำหนักไม่ครบ 100 ปิดปุ่มบันทึก" ผ่าน UI ไม่ได้แล้ว (slider รวม 100 เสมอ) ข้อความเตือน/weightsSum คงไว้สำหรับค่าเดิมที่ไม่ครบ 100

## ข้อเสนออาจารย์: เนื้อหา HTML

- [x] dependency: tiptap (react, pm, starter-kit, underline, subscript, superscript, link), dompurify; server: nh3
- [x] DB: `lessons.content_html`, `lesson_activities.instructions_html` (ALTER TABLE มีเงื่อนไขใน `_ensure_html_columns`) คง `*_md` ไว้
- [x] server กรองด้วย `server/html_sanitize.py::sanitize_html` ที่ validator ของ LessonUpdate/ActivityUpdate; ซ่อน `content_html` เหมือน `content_md`; เงื่อนไขเผยแพร่นับ HTML หลังตัด tag
- [x] web: `RichTextEditor` + `RichContent` (`platform/RichText.tsx`), บทเก่าใช้ `initialHtml` จาก Markdown เป็นค่าเริ่มต้น editor
- ผลตรวจ: check.sh PASS (BE ผ่าน 776) · tsc ผ่าน · ui_checks_phase3 158/158 · เทสต์ใหม่ server 6 ข้อ ย้อนโค้ดซ่อน `content_html` แล้ว `test_lesson_html_is_hidden_from_non_managers` ล้มจริง
- bundle (gzip, vite build): JS หลัก 266.93 → 341.51 kB (+74.6) และ editor แยก lazy chunk 131.79 kB (โหลดเมื่อเปิดหน้าแก้ไข) · CSS 44.72 → 44.95 kB
- ยังไม่ได้ตรวจ: เบราว์เซอร์จริง (ธีมสว่าง/มืดของแถบเครื่องมือ), ALTER TABLE กับ `viper_db` จริง (จะรันตอนเริ่ม backend), ui_checks.py/touch

## ระบบเกณฑ์การตรวจ (Q59–Q78, 4 ธ.ค. 2569)

- [x] spec: `tasks/lab-grading-spec.md` · plan ข้อ 38–44 · งานใหม่ T6b, T6c และแก้ T8–T10
- ยังไม่ได้ตรวจ: ตัวเลขความเข้มงวดทุกตัว (รวมระยะคลาดมุมภาพ 40/20/10 → 10/5/2 px และ brisque ×1.2/1.1/1.05 ที่ไม่ได้ถาม) ต้องทดลองกับงานตัวอย่าง 5–10 ชิ้น
- รอบสอง (ยังไม่อยู่ในงาน): F1 ของกรอบ yolo-detect + ไฟล์ label เป้าหมาย

## แก้ bug จากจุดตรวจ 3

- [x] ข้อ 1 เฉลยถูกทับด้วยข้อมูลหายหลัง reload: localStorage เก็บค่าที่ผู้ใช้ตั้ง (params, รูปของ Multi Image Input, กรอบ/class, ไฟล์ประเมิน) ทุกโหนด และโหมดเฉลยโหลดจาก server ทุกครั้งที่กด "แก้เฉลยใน Lab" · ลบเส้นเชื่อมไม่ล้างค่าที่ผู้ใช้ตั้ง
- ข้อตัดสินใจ: บทที่ server ยังไม่มีเฉลย คงแท็บเดิมไว้ (ไม่ล้างงานที่ยังไม่ได้เก็บ) · แท็บเหมือนเฉลยบน server คงแท็บเดิม (ผลรันไม่หาย) ต่างกันใช้ของ server พร้อมแจ้งเตือน
- ยังไม่ได้ตรวจ: ทดสอบกับ backend จริง (ตรวจด้วย `ui_checks_phase3.py` ที่ mock API) · รันโหนดต้นทางแล้ว classification-evaluation ที่อยู่ถัดไปอาจเสียไฟล์ประเมิน (payload เหลือแค่ params, อ่านจากโค้ด ยังไม่ได้ทำซ้ำ) · โหมด lesson เทียบ draft โดยนับลำดับ key ซึ่ง JSONB เรียงใหม่ อาจทำให้แทนแท็บเดิมทั้งที่เหมือนกัน (ยังไม่ได้ตรวจ)
- [x] ข้อ 2 เกณฑ์อัตโนมัติของ Lab YOLO: `yolo-train` เป็นผลปลายทางเสมอ, เกณฑ์ `higher` แยกต่อชนิดโหนด, ค่าอ้างอิง 0 หรือไม่มี (จำนวน/อัตราส่วน) มีคำเตือนที่เกณฑ์ในหน้าออกแบบ
- [x] ข้อ 3 mAP กลับทิศ: ชุด val 2 ภาพเล็กเกินไป ไม่แก้สูตร จดเป็นข้อจำกัดใน `tasks/lab-grading-spec.md`
- ข้อตัดสินใจ: คำเตือนทำที่ server (`warnings` ของผู้สอน) ไม่ครอบเกณฑ์ภาพ/mask/matrix · บทเดิมได้เกณฑ์ mAP เพิ่ม (น้ำหนัก 0) เมื่อเก็บเฉลยอีกครั้ง
- ยังไม่ได้ตรวจ: เทรนเฉลย YOLO จริง และเบราว์เซอร์กับ backend จริง
- [x] ข้อ 5 Multi Image Input โหมดเฉลย: อัปโหลดแทนที่รูปเดิม, เอารูปออกทีละรูปได้ (ผู้เรียนไม่เห็นปุ่ม), ไฟล์ชื่อและขนาดเท่าเดิมใช้ไฟล์ของบทตัวเดิม (ทั้ง Image Input)
- ข้อตัดสินใจ: เทียบแค่ชื่อกับขนาด (ไม่เทียบเนื้อไฟล์) · ไฟล์ที่ซ่อนจากผู้เรียนไม่ถูกใช้ซ้ำ · ไฟล์ของบทที่ค้างไม่ลบ (T12)
- ยังไม่ได้ตรวจ: backend จริง · ไม่มีเทสต์เฉพาะว่าผู้เรียนไม่เห็นปุ่มเอารูปออก (ใช้เงื่อนไขเดียวกับปุ่มอัปโหลด)
- [x] ข้อ 4 โหมดเฉลยมีปุ่ม "โหลด Template" (ทางการ/ของฉัน) ลงแท็บเฉลยปัจจุบัน: ภาพ `/static/samples` อัปโหลดเป็นไฟล์ของบท กรอบของ YOLO Dataset Builder ย้ายไป path ใหม่ ล้มกลางทางไม่แทน canvas
- ข้อตัดสินใจ: ภาพที่อัปโหลดผู้เรียนเห็น · path อื่นคงไว้และแจ้งชื่อไฟล์ · หน้า Templates "เปิดใน Lab" ยังเปิดแท็บใหม่เหมือนเดิม
- ยังไม่ได้ตรวจ: backend จริง (รวม CORS ของ `/static/samples` เมื่อตั้ง `VITE_API_BASE`) · หน้าตาปุ่ม/หน้าต่างในเบราว์เซอร์จริงที่ 375
- ข้อจำกัดที่รู้: กรอบที่อ้าง path ซึ่งไม่ใช่ไฟล์ของบท (Template ของตัวเอง) ลบจากหน้าเว็บไม่ได้ เลือกภาพใหม่แล้วเก็บเฉลยยังได้ 422
- [x] ข้อ 6 "ดูรายละเอียด" ใช้ป้ายของค่าดิบ (`RAW_LABELS`) เกณฑ์จำนวนเป็น "จำนวนที่ได้" ; หน้าตั้งเกณฑ์ยังใช้ `METRIC_LABELS` เดิม
- ข้อตัดสินใจ: ratio เป็น "ค่าที่ได้" และ structure เป็น "โครงสร้างที่ตรง (%)" ตามค่าที่ `grading.py` ส่งจริง
- [x] ข้อ 7 หน้างานที่ส่งถามซ้ำทุก `POLL_MS` ระหว่างมีงานรอคิว/กำลังตรวจ หยุดเมื่อไม่มีงานค้างหรือปิดหน้าต่าง
- [x] ข้อ 8 ปุ่ม Settings ของทุกโหนดมี `aria-label` "Open <ชื่อโหนด> settings"
- ยังไม่ได้ตรวจ (ข้อ 6–8): เบราว์เซอร์กับ backend จริง · ถ้าโหลดพลาดหนึ่งรอบระหว่าง poll ข้อความผิดพลาดค้างจนกด "โหลดใหม่"
- [x] ข้อสังเกต E2E รอบซ้ำข้อ 1 เกณฑ์ `higher` ที่ผู้เรียนเห็นใช้ประโยคเดียวกัน: ส่ง `node_type` เฉพาะชนิดที่ผู้เรียนเพิ่มเองได้หรือเห็นในโจทย์ ไม่งั้นต่อท้าย "(ข้อ N)"
- ยังไม่ได้ตรวจ: เบราว์เซอร์กับ backend จริง · หน้างานที่ส่งของผู้สอน (เกณฑ์ที่ถูกลบแล้ว) ยังใช้ประโยคกลางแบบไม่มีเลขข้อ
- ข้อสังเกตที่ยังไม่แก้: Template ทางการ 10 epoch ทำให้ค่าอ้างอิง 0 ใน 2/3 เกณฑ์ · reload เต็มหน้าแล้วผลรันในแท็บเฉลยหาย · ลบเส้นแล้ว reload ทันที เส้นกลับมา · ClientDisconnect ใน `require_lesson_asset_access` (`lesson_assets.py:400`)
- [x] Q88 ห้ามเปิดคอร์สเมื่อเกณฑ์ที่น้ำหนักมากกว่า 0 มีค่าอ้างอิงเป็น 0 หรือไม่มีค่า (`ZERO_REFERENCE_BLOCKER`) คำเตือนบอกผลต่อคะแนนจริง ไม่แก้วิธีคิดคะแนน
- [x] Q89 (Q96–Q99) Template ทางการ Shapes: ภาพ 30 ภาพ (val 6) และ 30 epoch · เฉลย mAP 0.91, F1 0.81, accuracy 0.75 · โมเดล 1 epoch ได้ 0/10
  - ฐานที่มี Template อยู่แล้วต้องรันสคริปต์เอง (ยังไม่ได้รันกับ `viper_db`): backup ด้วย `scripts/backup.sh <ไฟล์ปลายทาง.tar.gz>` ก่อน แล้ว `.venv/bin/python scripts/migrate_shapes_template.py --dry-run --yes-real-db` ตรวจผล แล้วรันอีกครั้งโดยเอา `--dry-run` ออก
  - ข้อจำกัด (Q98): บทที่คัดลอก Template ไปแล้วยังเป็นรุ่นเดิม ผู้สอนต้องโหลด Template ใหม่เอง
  - [x] ตัดสินใจ: สคริปต์แทน seed รุ่นก่อน 24 พ.ย. (100 epoch) ด้วย และรุ่น 10 epoch เหมือนเดิม
  - ยังไม่ได้ตรวจ: E2E ในเบราว์เซอร์กับ backend จริง, ผู้เรียนที่ตั้ง 31–35 epoch (เพดาน), เวลาเทรนบนเครื่องอื่น
- [x] Q100/Q103 การเทรนครั้งแรกหลังเปิด backend ได้ผลต่างจากครั้งถัดไป (ultralytics `utils/events.py` เรียก `random.random()` ตอน import ครั้งแรก): `yolo_adapter.train()` ตั้ง seed ซ้ำใน callback `on_pretrain_routine_start`
  - [ ] ต้องรันเฉลยใหม่ทุกบทที่ใช้ Template YOLO ทั้งใน `viper_course_tmp` (บท 88 และ 89 รันแล้ว) และ `viper_db`
  - Q105 ยังไม่ได้ตรวจ: การเทรนพร้อมกันหลายงานใน backend เดียวใช้ `random` ส่วนกลางร่วมกัน ผลอาจเพี้ยน
- [ ] Q101/Q104 (งานแยก ยังไม่ทำ) classification-evaluation ตัดสิน accuracy จากภาพเดียว (`multi_003.jpg` มี 3 ชิ้น และอยู่ในชุด train) · ถ้าจะประเมินจากชุด val (6 ภาพ 13 ชิ้น) ต้องแก้ `server/workflow_runner.py:630`, `yolo_classification_evaluator.py` และ `lib/runners/evaluation.tsx:41` ซึ่งกระทบความหมายของโหนดใน Lab ปกติ
- [x] Q102/Q178 ส่งงานที่มี YOLO Train แต่ไม่มีโมเดลที่เทรนสำเร็จของตัวเองในบทนี้ ได้ 409 และไม่สร้างงาน (`trained_model` ใช้ร่วมกับการตรวจ)
- ข้อจำกัดของ Q88: คอร์สที่เปิดไปแล้วไม่ถูกปิดเองเมื่อเกิดปัญหานี้ภายหลัง · ระหว่างเฉลยยังรันไม่จบ (`reference_status` ไม่ใช่ `done`) ยังเปิดคอร์สได้
- ยังไม่ได้ตรวจ (Q88): เบราว์เซอร์กับ backend จริง
- [x] เกณฑ์น้ำหนัก 0 ที่ไม่มีค่าอ้างอิงหรือเปิดไฟล์เป้าหมายไม่ได้ ได้ 0% พร้อมเหตุผล งานยังตรวจสำเร็จ (น้ำหนักมากกว่า 0 ยัง raise เหมือนเดิม)
- [x] แถบเตือนของคอร์สที่เปิดอยู่ใช้ข้อความกลาง ไม่อ้างว่าคอร์สไม่มีเนื้อหา
- [x] Q90 ผู้เรียนไม่ได้รับเกณฑ์น้ำหนัก 0 ใน `criteria` ของงานที่ส่ง ผู้สอนยังเห็นครบ
- [x] Q91 เกณฑ์น้ำหนัก 0 ไม่เตือนเรื่องค่าอ้างอิงเป็น 0 หรือไม่มีค่า (คำเตือน "เฉลยไม่มีโหนด" ยังอยู่)
- [x] Q92/Q177 โหนดของผู้เรียนที่ล้มไม่ทำให้ทั้งงาน failed: ข้ามโหนดนั้นกับลูกหลาน เกณฑ์ที่ไม่มีผลได้ 0% พร้อมเหตุผล (การรันเฉลยยังเข้มงวด)
  - ข้อตัดสินใจ: ผู้เรียนเห็นสาเหตุเฉพาะข้อความที่ตัวรันเขียนเอง (`NodeError`) ข้อความจาก library เห็นแค่ "รันไม่สำเร็จ" ผู้สอนเห็นสาเหตุจริง
  - ข้อตัดสินใจ Q180 (ผู้ใช้ยืนยัน): MemoryError/OSError ในโหนดนับเป็นระบบตรวจขัดข้อง ส่งใหม่ได้ · ชื่อ model ที่ยาวเกินของผู้เรียนยังได้ 0%
  - ข้อที่ค้าง: ผู้เรียนทำให้เกิด MemoryError ได้ (snake `init_points` ใหญ่มาก) จึงขึ้นระบบตรวจขัดข้องแทน 0%
  - ยังไม่ได้ตรวจ: เบราว์เซอร์กับ backend จริง
- [x] Q182–Q187 โหนดที่ต่อ input ไม่ครบไม่รันตอนตรวจและไม่จับคู่เกณฑ์ (กติกาตาราง `REQUIRED_HANDLES`/`MAY_RUN_UNCONNECTED` ใน nodeCatalog.ts ตรงกับ server) จับคู่ spare เลือกตัวที่รันผ่านก่อน · ส่งงานมีกล่องเตือน ลบแล้วส่ง/ส่งโดยปล่อยไว้/ยกเลิก
  - ข้อตัดสินใจ: โหนดต่อไม่ครบยังใช้บอกเหตุผล 0% เมื่อไม่มีโหนดอื่นของชนิดนั้น · ถ้าโหนดต่อไม่ครบเป็น locked ทั้งหมด ไม่แสดงปุ่มลบ
  - ยังไม่ได้ตรวจ: เบราว์เซอร์กับ backend จริง (บท 103)
- [x] Q193/Q194 ผู้เรียนเห็นแค่ชื่อชนิดโหนด: กล่องเตือนรวมชนิดเดียวกัน "SIFT (2 โหนด)" และเลือกโหนดไว้ระหว่างกล่องเปิด · learner_reason ไม่มี id (ผู้สอนยังเห็นเต็ม) · ชื่อชนิดฝั่ง server `NODE_LABELS` มีเทสต์ว่าตรงกับเว็บ
- [x] Q201 แท็บ Lab ใน localStorage ผูกกับเจ้าของ (`n2n_tabs_owner`): บัญชีอื่นเข้าระบบโดยไม่ logout ได้แท็บว่าง · LabPage ผูก key กับ user id
  - ยังไม่ได้ตรวจ: สลับบัญชีโดยไม่ reload (ไม่มีทางกดใน ui_checks), draft ที่ค้างของบัญชีก่อนตอน LabPage ถูกถอด
- [x] Q226 โหนดที่รันล้มแสดง error จาก server แทน "Running …" (`FlowCanvas.tsx` `faultData`) และ YOLO Detect/Grad-CAM ทิ้งผลรอบก่อน · ตรวจใน Lab จริงบน `viper_course_tmp`: รันสำเร็จแล้วรันด้วย .pt ที่ไม่ใช่ YOLO ภาพเก่าหาย ข้อความ error สีแดง
  - ยังไม่ได้ตรวจ: Grad-CAM ในเบราว์เซอร์จริง · ธีมสว่างของข้อความ error สีแดง
- [x] Q92 หน้ารายการ `/teach` แสดง publish blockers ในแถวคอร์ส (จำนวนข้อ + ข้อแรก "และอีก N ข้อ") · ตรวจ: `tsc -b` ผ่าน, ui_checks_phase3 410/410
  - ยังไม่ได้ตรวจ: เบราว์เซอร์จริงกับ server จริง, ธีมมืด, หน้าตาด้วยตา (ยังไม่ได้ถ่ายภาพ)
- [x] Q93 เกณฑ์ที่ตรวจไม่ได้: ผู้สอนเห็น id เกณฑ์กับสาเหตุ ผู้เรียนเห็นข้อความกลาง ความขัดข้องอื่นยังเป็น "ระบบตรวจขัดข้อง"
- ข้อตัดสินใจ (Q93): งานที่ค้างคิวระหว่างเฉลยกำลังรันใหม่ นับเป็นระบบขัดข้อง (ส่งใหม่ได้) ไม่ใช่เกณฑ์ผิด
- [x] Q94 โหนดของเกณฑ์หายจากเฉลย: น้ำหนัก 0 ไม่เตือน น้ำหนักมากกว่า 0 เตือนและกันการเปิดคอร์สทุก metric ไม่ต้องรอรันเฉลย (`_lost_node_criteria`)
- ข้อตัดสินใจ (Q94): เกณฑ์ `bbox` ที่โหนดหายเป็น blocker แต่คำเตือนไม่บอกว่าตรวจไม่สำเร็จ เพราะยังไม่ตรวจ bbox (ได้ 0)
- [x] Q95 `GET` activity ของผู้เรียนและพรีวิวแบบผู้เรียนไม่มีเกณฑ์น้ำหนัก 0 ผู้สอนยังเห็นครบ
- [x] Q106 ผู้สอนสั่งรันเฉลยใหม่ได้ (`?force=true`, ปุ่ม "รันเฉลยใหม่" ในหน้าออกแบบ Lab)
- วิธีใช้ (Q106): หลังอัปเดตโค้ด เปิดบท YOLO ที่รันเฉลยไว้ก่อน 06233801 แล้วกด "รันเฉลยใหม่" จากนั้นสั่งตรวจใหม่ถ้าต้องการให้งานเดิมเปลี่ยนคะแนน
- ข้อสังเกต (Q106) ยังไม่แก้: ระหว่างรันใหม่ ส่งงานใหม่ได้ 409 และงานที่ค้างคิวจะ failed "ระบบตรวจขัดข้อง" · ถ้ารันใหม่ไม่สำเร็จ ผลเฉลยเดิมหายไปแล้ว ส่งงานไม่ได้จนรันผ่าน · dialog ไม่บอกว่างานที่รอตรวจจะ failed และผู้สอนเห็นเหตุผลแค่ "ระบบตรวจขัดข้อง" (E2E รอบ 10 งาน 29) · งานที่ใช้ไฟล์เฉลย (mask/matrix) ซึ่งกำลังตรวจตอนกดรันใหม่ อาจได้ข้อความผิดว่า "ผู้สอนต้องแก้เกณฑ์" (อ่านจากโค้ด ยังไม่ได้ทำซ้ำ)
- ยังไม่ได้ตรวจ (Q106): สั่งตรวจใหม่งานเดิมหลังรันเฉลยใหม่ · ปุ่มตอนสถานะ failed · ผู้สอนคนอื่นที่ไม่ใช่เจ้าของคอร์ส
- [x] Q120–Q122 รายการ "ไฟล์ของบท" (หน้าต่างแก้บทใน `/teach/{c}`) บอกรุ่นเฉลยปัจจุบัน ป้าย "จากเฉลย v{N}" และ "ใช้ในเฉลย" เฉพาะผู้จัดการคอร์ส ไม่มีป้าย "เก่า" อัตโนมัติ
- ข้อสังเกต (Q120): "ใช้ในเฉลย" ดูเฉพาะ workflow ของเฉลย ไฟล์เป้าหมายของเกณฑ์ (`target_file`) ไม่ติดป้ายนี้
- ยังไม่ได้ตรวจ (Q120): เบราว์เซอร์จริงกับ backend จริง · ALTER TABLE บน PostgreSQL
- [x] Q127 ซ่อนปุ่ม "เก็บภาพเป็นไฟล์ของบท" ด้วย `SHOW_KEEP_REFERENCE_FILES = false` (endpoint ยังอยู่)
- [x] Q129 ตาราง `lesson_answer_versions` บันทึกเมื่อเนื้อเฉลยเปลี่ยน (ย้ายตำแหน่งโหนดหรือแก้เกณฑ์ไม่นับ)
- [x] Q128/Q130/Q131 ไฟล์ของบทแยกตามรุ่นเฉลย, ปุ่ม "ใช้เฉลยรุ่นนี้", ผู้เรียนไม่เห็นไฟล์ของรุ่นเก่าในรายการ · E2E ผ่านบน `viper_course_tmp`
- ข้อตัดสินใจ (Q129): เฉลยที่มีอยู่ก่อนตารางนี้ไม่ถูกบันทึกย้อนหลัง การเปลี่ยนครั้งแรกจึงย้อนกลับไปเฉลยเดิมไม่ได้ ไฟล์ของมันอยู่ใน "ก่อนมีประวัติ"
- ข้อตัดสินใจ (Q128): ไฟล์ Lab ที่เพิ่งอัปโหลดและยังไม่อยู่ในเฉลยใด อยู่ใน "ก่อนมีประวัติ" (กล่องพับ) ด้วย
- ยังไม่ได้ตรวจ (Q128–Q132): หน้าจอ 375 และธีมมืด · เฉลย YOLO ที่ใช้ model ของบท · เบราว์เซอร์กับ `viper_db` จริง
- [x] Q133 เกณฑ์ผูกกับเฉลยปัจจุบัน: ลบเกณฑ์ผลลัพธ์ที่เฉลยไม่มีชนิดนั้นแล้ว แบ่งน้ำหนักให้ที่เหลือ เฉลยที่ไม่มีผลให้ตรวจได้โครงสร้าง 100 พร้อมคำเตือน
- [x] Q134 ประวัติเก็บเกณฑ์ของแต่ละรุ่น (ค่าล่าสุดก่อนเปลี่ยนเฉลย) ย้อนรุ่นแล้วเกณฑ์กลับมาด้วย และไฟล์เป้าหมายถูกซ่อนอีกครั้ง
- ข้อตัดสินใจ (Q133): เกณฑ์ที่ชนิดผลยังมีแต่โหนดเดิมหาย (เช่น นับของ SIFT เมื่อเฉลยใช้ ORB) ย้ายไปโหนดใหม่ รวมเกณฑ์ค่าขั้นต่ำที่ตั้งตัวเลขเอง
- ข้อตัดสินใจ (Q134): เกณฑ์ที่เก็บไว้ใช้ไม่ได้ (เช่น ไฟล์เป้าหมายถูกลบ) ใช้กฎ Q133 กับเกณฑ์ปัจจุบันแทน บันทึกใน audit (`criteria_source`)
- ไม่แก้ข้อมูลเกณฑ์ที่ค้างในฐาน (Q135) กฎทำงานเมื่อกดเก็บเฉลยครั้งถัดไป
- [x] Q137 "เก็บเฉลย" ใน Lab ของบทที่มี Lab: ยืนยันครั้งเดียวแล้วเก็บ Template และตั้งเป็นเฉลยต่อกัน ซ่อนปุ่ม "อัปเดตเฉลยจาก Template" (`SHOW_UPDATE_FROM_TEMPLATE`)
- [x] Q137 เฉลยและเกณฑ์เหมือนเดิม: ไม่เพิ่ม version ไม่ล้างผลเฉลย ไม่รันใหม่ (ตำแหน่งโหนดที่ย้ายยังถูกเก็บ)
- ข้อตัดสินใจ (Q137): dialog ไม่ตรวจว่าเฉลยเหมือนเดิมก่อนถาม ใช้ข้อความ "ถ้าเฉลยหรือเกณฑ์เปลี่ยน จะเป็น version N+1" แล้วแจ้งผลจริงหลังเก็บ
- ข้อตัดสินใจ (Q137): รันเฉลยที่ล้มเหลวไม่ถูกรันใหม่จากการเก็บเฉลยเดิม ใช้ปุ่ม "รันเฉลยใหม่" · ย้ายโหนดระหว่างเฉลยกำลังรัน นับเป็น version ใหม่
- [x] Q138–Q142 น้ำหนักเกณฑ์เป็น slider โครงสร้าง ↔ ผลลัพธ์ + แถบแบ่งส่วน (`platform/weights.ts`, `WeightSplit.tsx`) · slider รายเกณฑ์ปิดด้วย `SHOW_PER_CRITERION_WEIGHTS` · server ไม่เปลี่ยน
- ข้อตัดสินใจ (Q139): server เก็บแค่คะแนนจำนวนเต็ม เมื่อส่วนผลลัพธ์น้อยกว่า 100 % ที่พิมพ์อาจแสดงต่างไปเล็กน้อยหลังโหลดใหม่
- ยังไม่ได้ตรวจ (Q138–Q142): กับ backend จริง (ตรวจด้วย API จำลอง) · นิ้วจริงบนมือถือ (จำลอง touch ใน Chromium) · screen reader · เกณฑ์ผลลัพธ์เกินประมาณ 7 ข้อบนจอ 375
- [x] Q146, Q149–Q151 เกณฑ์รายโหนด (`node_id`) สร้างให้ทุกโหนดที่วัดค่าได้ โหนดกลางทาง 0 · เกณฑ์เดิมไม่มี `node_id` ตรวจแบบเดิม · ผู้เรียนไม่เห็น `node_id`/เลขโหนด
- [x] Q152, Q154–Q157 หน้าตั้งเกณฑ์: ชื่อ #1/#2 (ลำดับจาก server `node_order`), ปุ่มความเข้มงวดชุดเดียว, เพิ่มได้เฉพาะโหนดของเฉลย · ซ่อนด้วย `SHOW_PER_CRITERION_STRICTNESS`, `SHOW_REFERENCE_SOURCE`, `SHOW_NON_ANSWER_MODES`
- ข้อตัดสินใจ (Q149): จับคู่ตามลำดับเฉพาะโหนดที่ยังไม่ถูกจับด้วย id โหนดเดียวจึงไม่ได้คะแนนสองข้อ
- ข้อตัดสินใจ (Q155): เกณฑ์ไฟล์เป้าหมาย/ตัวเลขเดิม (อ่านอย่างเดียว) ไม่ตามปุ่มกลาง
- รอผู้ใช้ตัดสินใจ: เกณฑ์ "กำหนดเอง" ไม่มีปุ่มกลับไปใช้ระดับกลางแล้ว (ต้องลบแล้วเพิ่มใหม่) · หน้างานที่ส่งของผู้สอนยังไม่บอก #1/#2
- ยังไม่ได้ตรวจ (Q146–Q157): `viper_db` · เฉลยที่มีโหนดวัดค่าได้เกิน 19 · บัญชีจริงบนมือถือ
- [x] Q152 พรีวิวเฉลยในหน้าออกแบบ Lab ใช้ชื่อโหนดเดียวกับเกณฑ์ · หน้างานที่ส่งของผู้สอนยังใช้ label เดิม
- [x] Q158, Q160–Q162 พรีวิวเฉลยย่อระยะห่างด้วยอัตราส่วนเดียว (`platform/compactPositions.ts`) ตำแหน่งที่บันทึกไม่เปลี่ยน · ยังไม่ได้ดูด้วยตาในเบราว์เซอร์จริง
- [x] Q158 (เปลี่ยนเป็น ก), Q159 พรีวิวเฉลยจัดคอลัมน์ตามการไหล (`PREVIEW_LAYOUT = 'layered'`) · แบบย่ออัตราส่วนเดียวยังอยู่ (`'scaled'`) · ยังไม่ได้ดูกับเฉลยจริงในเบราว์เซอร์
- [x] Q163 ช่อง "ได้ 0% ที่" ของเกณฑ์ ratio แสดง placeholder ตามระดับ (`RATIO_ZERO_SPAN` ฝั่งเว็บต้องตรงกับ `server/grading.py`)
- [x] Q164–Q168 เกณฑ์เทียบเฉลยคิดเป็น % ห่าง ตามกลุ่มโหนด (`PCT_BANDS` ใน `server/schemas.py`) และปุ่ม (i) · ค่าเก่าที่แปลงแล้วไม่ได้ 0 ≤ เต็ม < ศูนย์ ≤ 100 ใช้ระดับปกติ · ค่าตารางยังไม่ได้ลองกับงานตัวอย่างจริง
- [x] Q170–Q173 ปิดระบบ % ด้วย `PERCENT_CRITERIA = False` (`server/schemas.py`) กลับไปใช้หน่วยเดิม · FLANN ผ่อนปรน ±40 (`MATCHER_LENIENT` ต้องตรงกับ `criteria.ts`) · ปุ่ม (i) แสดงหน่วยเดิม · ค่า % ที่เคยพิมพ์ยังเก็บไว้

## D1 เตรียมไฟล์ deploy (Q254–Q260)

- [x] `docker-compose.prod.yml`, `deploy/` (Caddy), `.env.prod.example`, `docs/deploy.md`
- [x] ~~`TRAINING_WORKERS` จาก env~~ เลิกใช้: ตั้งในหน้า Dashboard แทน (Q265b), `VIPER_DB_CONTAINER` ใน backup/restore, `scripts/backup-cron.sh`
- [x] Q261: ไม่ทำ `GRADING_SLOTS` จาก env (ผู้ใช้ตัดสิน) หลังขึ้น VM ให้ admin ตั้ง `grading_concurrency` เป็น 6 ที่กล่อง ตั้งค่าระบบ บน Dashboard ผู้ดูแล
- [x] Q262: Dockerfile ติดตั้ง torch 2.13.0 และ torchvision 0.28.0 แบบ CPU ก่อน requirements.txt (ไม่แก้ requirements.txt) และ guard `sed` ของ basicsr ซึ่งไม่อยู่ใน requirements.txt แล้ว (เดิม build ล้ม)
- ตรวจแล้ว (เครื่อง arm64): build backend และ web ผ่าน, torch `2.13.0+cpu` cuda=False, cv2 4.5.5 + SURF, `import server.main`, YOLO predict, `caddy validate` ผ่านทั้ง `:80` และโดเมน
- ยังไม่ได้ตรวจ: build บน amd64 (VM), เปิด stack จริง (`up`), ขั้นตอนใน `docs/deploy.md` บน VM
- ข้อสังเกต: HTTPS อัตโนมัติใช้ไม่ได้ถ้าโดเมนชี้ IP ภายใน
