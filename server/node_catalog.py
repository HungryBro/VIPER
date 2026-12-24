"""Node types a lesson Lab may use: the enabled groups of the web app's catalog.

my-react-flow-app/src/lib/nodeCatalog.ts is the source; tests/test_node_catalog.py
fails when the two differ.
"""

_GROUPS: dict[str, tuple[str, ...]] = {
    "Input": ("image-input", "multi-image-input", "model-input"),
    "Frequency Domain": (
        "fourier-spectrum", "frequency-filter", "notch-filter", "fourier-combine", "gaussian-convolution",
    ),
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

# Q184/Q187, as nodeCatalog.ts has them: the handles a node needs an edge on each of, and the
# nodes that need no edge at all (a classification-evaluation in file mode needs none either).
REQUIRED_HANDLES: dict[str, tuple[str, ...]] = {
    "bfmatcher": ("file1", "file2"),
    "flannmatcher": ("file1", "file2"),
    "psnr": ("input1", "input2"),
    "ssim": ("input1", "input2"),
    "fourier-combine": ("input1", "input2"),
}
# Q194: the names nodeCatalog.ts gives the lesson's node types, which is all a learner is told of a node.
NODE_LABELS: dict[str, str] = {
    "image-input": "Image Input", "multi-image-input": "Multi Image Input", "model-input": "Model Input",
    "fourier-spectrum": "Fourier Spectrum",
    "frequency-filter": "Frequency Filter",
    "notch-filter": "Notch Filter",
    "fourier-combine": "Fourier Combine",
    "gaussian-convolution": "Gaussian Convolution",
    "sift": "SIFT", "surf": "SURF", "orb": "ORB",
    "bfmatcher": "BFMatcher", "flannmatcher": "FLANN Matcher",
    "homography-align": "Homography Align", "affine-align": "Affine Align",
    "otsu": "Otsu's Threshold", "snake": "Snake (Active Contour)",
    "classification-evaluation": "Classification Evaluation", "detection-evaluation": "Detection Evaluation",
    "yolo-dataset": "YOLO Dataset Builder", "yolo-train": "YOLO Train",
    "yolo-detect": "YOLO Detect / Test", "yolo-gradcam": "YOLO Grad-CAM",
    "brisque": "BRISQUE", "psnr": "PSNR", "ssim": "SSIM",
    "save-image": "Save Image", "save-json": "Save JSON",
}
MAY_RUN_UNCONNECTED = frozenset({"image-input", "multi-image-input", "model-input", "yolo-train", "save-image", "save-json"})
