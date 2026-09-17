import cv2
import numpy as np

def compute_dhash(image_path: str, hash_size: int = 8) -> str:
    """Compute difference hash (dhash) for an image.
    Resizes image to (hash_size + 1) x hash_size, computes grayscale diffs.
    Returns 64-bit hex string for hash_size=8.
    """
    try:
        # Load image via cv2, or fallback if needed
        # We use imdecode to handle paths properly
        img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None
        
        resized = cv2.resize(img, (hash_size + 1, hash_size))
        diff = resized[:, 1:] > resized[:, :-1]
        
        # Convert boolean array to hex string
        return '{:016x}'.format(int(''.join(['1' if b else '0' for b in diff.flatten()]), 2))
    except Exception:
        return None

def hamming_distance(hash1: str, hash2: str) -> int:
    """Compute Hamming distance between two hex strings."""
    if not hash1 or not hash2:
        return 999
    try:
        val1 = int(hash1, 16)
        val2 = int(hash2, 16)
        return bin(val1 ^ val2).count('1')
    except Exception:
        return 999


# Color scoring logic using LAB space
COLOR_BGR = {
    "red": (0, 0, 255),
    "green": (0, 255, 0),
    "blue": (255, 0, 0),
    "yellow": (0, 255, 255),
    "orange": (0, 165, 255),
    "purple": (128, 0, 128),
    "pink": (203, 192, 255),
    "white": (255, 255, 255),
    "black": (0, 0, 0),
    "gray": (128, 128, 128),
    "brown": (42, 42, 165)
}

def get_lab_colors():
    lab_colors = {}
    for k, v in COLOR_BGR.items():
        bgr = np.uint8([[list(v)]])
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)[0][0]
        lab_colors[k] = lab
    return lab_colors

LAB_COLORS = get_lab_colors()
import os

def compute_color_score(image_path: str, target_color: str, bbox: list = None, photo_id: int = None, orig_width: int = None, orig_height: int = None) -> float:
    """Compute how much of the image or bbox matches the target named color using LAB Euclidean distance.
    Returns a score between 0.0 and 1.0.
    """
    target = target_color.strip().lower()
    if target not in LAB_COLORS:
        return 0.0

    if not os.path.exists(image_path):
        if photo_id is not None:
            image_path = f"data/thumbnails/{photo_id}.jpg"
            if not os.path.exists(image_path):
                return 0.0
        else:
            return 0.0

    img = cv2.imread(image_path)
    if img is None:
        return 0.0
    
    if bbox and len(bbox) == 4:
        h, w = img.shape[:2]
        x1, y1, x2, y2 = [float(v) for v in bbox]
        if orig_width and orig_height:
            x1 = x1 * w / orig_width
            x2 = x2 * w / orig_width
            y1 = y1 * h / orig_height
            y2 = y2 * h / orig_height
        x1, y1 = max(0, int(x1)), max(0, int(y1))
        x2, y2 = min(w, int(x2)), min(h, int(y2))
        if x2 > x1 and y2 > y1:
            img = img[y1:y2, x1:x2]

    lab_img = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    target_lab = np.array(LAB_COLORS[target], dtype=np.float32)
    
    dist = np.sqrt(np.sum((lab_img - target_lab)**2, axis=-1))
    
    threshold = 50.0
    matching_pixels = np.sum(dist < threshold)
    total_pixels = dist.shape[0] * dist.shape[1]
    if total_pixels == 0:
        return 0.0
    return float(matching_pixels / total_pixels)
