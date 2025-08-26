import os
import io
import base64
import requests
import numpy as np
from PIL import Image
from label_studio_ml.model import LabelStudioMLBase
from deepforest import main as deepforest_main
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class DeepForestModel(LabelStudioMLBase):
    def __init__(self, **kwargs):
        super(DeepForestModel, self).__init__(**kwargs)

        # Load pretrained deepforest model
        logger.info("🚀 Initializing DeepForest model...")
        self.model = deepforest_main.deepforest()
        self.model.load_model(model_name="weecology/deepforest-tree", revision="main")
        logger.info("✅ DeepForest model loaded successfully.")

    def _load_image(self, image_url):
        """Load image from base64, http(s), or local path."""
        logger.info(f"🔍 Starting _load_image with URL: {image_url}")
        try:
            if image_url.startswith("data:image"):
                logger.info("📝 Processing base64 encoded image")
                # Base64 encoded
                header, encoded = image_url.split(",", 1)
                image_bytes = base64.b64decode(encoded)
                return Image.open(io.BytesIO(image_bytes)).convert("RGB")

            elif image_url.startswith("http"):
                logger.info("🌐 Processing HTTP URL image")
                # Download from URL
                response = requests.get(image_url, timeout=10)
                response.raise_for_status()
                image_bytes = io.BytesIO(response.content)
                return Image.open(image_bytes).convert("RGB")

            else:
                logger.info("📁 Processing local file path")
                # Local file path - resolve relative to shared volume
                if image_url.startswith('/'):
                    logger.info(f"📍 Absolute path detected: {image_url}")
                    # Absolute path - check if it's a Label Studio upload path
                    if '/upload/' in image_url:
                        logger.info("🔄 Detected Label Studio upload path, attempting conversion")
                        # Convert /data/upload/1/filename.png to /data/media/upload/1/filename.png
                        # This handles the Label Studio media directory structure
                        path_parts = image_url.split('/upload/')
                        if len(path_parts) == 2:
                            resolved_path = f"/data/media/upload/{path_parts[1]}"
                            logger.info(f"🔄 Converting Label Studio path: {image_url} -> {resolved_path}")
                            try:
                                return Image.open(resolved_path).convert("RGB")
                            except FileNotFoundError as e:
                                logger.error(f"❌ Media path not found: {resolved_path}, error: {e}")
                                raise
                    # Try original path first
                    logger.info(f"🔍 Trying original path: {image_url}")
                    try:
                        return Image.open(image_url).convert("RGB")
                    except FileNotFoundError as e:
                        logger.warning(f"⚠️ Original path failed: {image_url}, error: {e}")
                        # If original path fails, try with media prefix
                        if image_url.startswith('/data/'):
                            media_path = image_url.replace('/data/', '/data/media/')
                            logger.info(f"🔄 Trying media path: {image_url} -> {media_path}")
                            try:
                                return Image.open(media_path).convert("RGB")
                            except FileNotFoundError as e2:
                                logger.error(f"❌ Media path also failed: {media_path}, error: {e2}")
                                raise e2
                        raise
                else:
                    # Relative path - assume it's relative to /data (shared volume)
                    resolved_path = os.path.join('/data', image_url.lstrip('/'))
                    logger.info(f"📂 Resolving relative path: {image_url} -> {resolved_path}")
                    return Image.open(resolved_path).convert("RGB")

        except Exception as e:
            logger.error(f"❌ Failed to load image: {image_url}, error: {e}")
            return None

    def predict(self, tasks, **kwargs):


        results = []

        logger.info(f"📌 Starting prediction for {len(tasks)} task(s).")

        for i, task in enumerate(tasks, start=1):
            image_url = task["data"].get("image")
            logger.info(f"[Task {i}] 📂 Processing image: {image_url}")

            # Load image
            image = self._load_image(image_url)
            if image is None:
                logger.warning(f"[Task {i}] ⚠️ Skipping task due to image load failure.")
                results.append({"result": []})
                continue

            # Save temporarily because DeepForest requires a file path
            temp_path = "/tmp/temp_image.png"
            image.save(temp_path)

            # Run prediction
            try:
                boxes = self.model.predict_image(path=temp_path, return_plot=False)
            except Exception as e:
                logger.error(f"[Task {i}] ❌ Prediction failed: {e}")
                results.append({"result": []})
                continue

            if boxes is None or boxes.empty:
                logger.warning(f"[Task {i}] ⚠️ No bounding boxes detected.")
                results.append({"result": []})
                continue

            logger.info(f"[Task {i}] ✅ Detected {len(boxes)} bounding box(es).")

            predictions = []
            for _, row in boxes.iterrows():
                predictions.append({
                    "from_name": "label",
                    "to_name": "image",
                    "type": "rectanglelabels",
                    "value": {
                        "x": row["xmin"] / image.width * 100,
                        "y": row["ymin"] / image.height * 100,
                        "width": (row["xmax"] - row["xmin"]) / image.width * 100,
                        "height": (row["ymax"] - row["ymin"]) / image.height * 100,
                        "rectanglelabels": ["Tree"]
                    },
                    "score": float(row["score"])
                })

            results.append({"result": predictions})

        logger.info("🏁 Prediction finished for all tasks.")
        return results

    def fit(self, completions, workdir=None, **kwargs):
        logger.info("⚙️ Training not implemented, using pretrained model only.")
        return {}
