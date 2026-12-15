import io
import logging
from pathlib import Path
import uuid

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import numpy as np
from PIL import Image, UnidentifiedImageError
import tensorflow as tf
from tensorflow.keras.applications.mobilenet_v2 import preprocess_input

from gradcam import GradCAMExtractor, generate_gradcam_visualizations

logger = logging.getLogger("rockguard")

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "rockfall_final.h5"
GENERATED_DIR = BASE_DIR / "generated"
(GENERATED_DIR / "gradcam" / "heatmaps").mkdir(parents=True, exist_ok=True)
(GENERATED_DIR / "gradcam" / "overlays").mkdir(parents=True, exist_ok=True)

app = FastAPI()

# ✅ allow React
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/generated", StaticFiles(directory=str(GENERATED_DIR)), name="generated")

if not MODEL_PATH.exists():
    raise RuntimeError(f"Model file not found at {MODEL_PATH}")

model = tf.keras.models.load_model(str(MODEL_PATH), compile=False)
print("✅ Model loaded successfully")

gradcam_extractor = None
try:
    gradcam_extractor = GradCAMExtractor(model)
    print(f"✅ Grad-CAM extractor ready (layer: {gradcam_extractor.target_layer_name})")
except Exception as exc:
    logger.warning("Grad-CAM extractor initialization failed: %s", exc)

class_names = ["High Risk", "Safe", "Warning"]


@app.get("/")
def root():
    return {"status": "backend ready"}


@app.post("/predict")
async def predict(file: UploadFile = File(...)):
    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty file uploaded.")

    try:
        original_image = Image.open(io.BytesIO(contents)).convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=400, detail=f"Unsupported or invalid image: {exc}")

    try:
        resized_image = original_image.resize((224, 224))
        img_array = np.array(resized_image)
        img_array = preprocess_input(img_array)
        img_array = np.expand_dims(img_array, axis=0)

        preds = model.predict(img_array, verbose=0)
        high, safe, warning = preds[0]
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Image prediction failed: {exc}")

    # 🔥 smarter decision logic (preserved unchanged)
    if high > 0.40:
        label = "High Risk"
        confidence = high
        class_index = 0
    elif warning > 0.40:
        label = "Warning"
        confidence = warning
        class_index = 2
    else:
        label = "Safe"
        confidence = safe
        class_index = 1

    record_id = uuid.uuid4().hex[:12]

    gradcam_result = {
        "available": False,
        "record_id": record_id,
        "target_layer": None,
        "heatmap_url": None,
        "overlay_url": None,
        "error": None,
    }

    if gradcam_extractor is not None:
        try:
            gradcam_result = generate_gradcam_visualizations(
                extractor=gradcam_extractor,
                preprocessed_array=img_array,
                original_image=original_image,
                class_index=class_index,
                output_root=GENERATED_DIR,
                record_id=record_id,
            )
        except Exception as exc:
            logger.exception("Grad-CAM generation failed for record %s", record_id)
            gradcam_result["error"] = str(exc)
    else:
        gradcam_result["error"] = "Grad-CAM extractor is not initialized."

    return {
        "class": label,
        "confidence": float(confidence),
        "probabilities": {
            "high_risk": float(high),
            "safe": float(safe),
            "warning": float(warning),
        },
        "gradcam": gradcam_result,
    }
