"""Node types a lesson Lab may use: the enabled groups of the web app's catalog.

my-react-flow-app/src/lib/nodeCatalog.ts is the source; tests/test_node_catalog.py
fails when the two differ.
"""

_GROUPS: dict[str, tuple[str, ...]] = {
    "Input": ("image-input", "multi-image-input"),
    "Feature Extraction": ("sift", "surf", "orb"),
    "Matching": ("bfmatcher", "flannmatcher"),
    "Object Alignment": ("homography-align", "affine-align"),
    "Classification": ("otsu", "snake"),
    "Evaluation": ("classification-evaluation", "detection-evaluation"),
    "Object Detection & XAI": ("yolo-dataset", "yolo-train", "yolo-detect", "yolo-gradcam"),
    "Quality Assessment": ("brisque", "psnr", "ssim"),
    "Saver": ("save-image", "save-json"),
}

LESSON_NODE_TYPES: dict[str, str] = {node_type: group for group, types in _GROUPS.items() for node_type in types}

# Nodes that train a model: wider result tolerance and an epoch limit in a lesson.
TRAINING_NODE_TYPES = {"yolo-train"}
