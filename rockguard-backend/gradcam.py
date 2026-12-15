from pathlib import Path
import numpy as np
from PIL import Image
import tensorflow as tf


def find_target_conv_layer(model: tf.keras.Model):
    """
    Inspects the loaded Keras model to locate the MobileNetV2 base model
    and its final convolutional activation layer.
    """
    base_model = None
    for layer in model.layers:
        if isinstance(layer, tf.keras.Model) or "mobilenet" in layer.name.lower():
            base_model = layer
            break

    if base_model is None:
        # Fallback: search top-level layers for the last 4D conv/relu layer
        for layer in reversed(model.layers):
            output_shape = getattr(layer, "output_shape", None)
            if output_shape is None and hasattr(layer, "output"):
                output_shape = tuple(layer.output.shape)
            if output_shape and len(output_shape) == 4:
                return model, layer.name, []
        raise ValueError("No suitable convolutional layer found in model.")

    # Prefer 'out_relu' (final MobileNetV2 conv activation), else last Conv2D/ReLU with 4D output
    target_layer_name = None
    for layer in base_model.layers:
        if layer.name == "out_relu":
            target_layer_name = layer.name
            break

    if target_layer_name is None:
        for layer in reversed(base_model.layers):
            if isinstance(layer, (tf.keras.layers.Conv2D, tf.keras.layers.ReLU)):
                target_layer_name = layer.name
                break

    if target_layer_name is None:
        raise ValueError(
            f"No convolutional layer found inside base model '{base_model.name}'."
        )

    base_index = model.layers.index(base_model)
    head_layers = model.layers[base_index + 1 :]
    return base_model, target_layer_name, head_layers


class GradCAMExtractor:
    """
    Caches the feature extractor and classifier head for single-pass
    prediction + Grad-CAM gradient computation without reloading the model.
    """

    def __init__(self, model: tf.keras.Model):
        self.model = model
        base_model, self.target_layer_name, self.head_layers = find_target_conv_layer(
            model
        )
        self.feature_model = tf.keras.Model(
            inputs=base_model.inputs,
            outputs=base_model.get_layer(self.target_layer_name).output,
        )

    def compute_heatmap(self, preprocessed_array: np.ndarray, class_index: int) -> np.ndarray:
        """
        Computes a normalized [0, 1] Grad-CAM heatmap for the given preprocessed
        image tensor (shape [1, 224, 224, 3]) and target class index.
        """
        img_tensor = tf.cast(preprocessed_array, tf.float32)

        with tf.GradientTape() as tape:
            conv_outputs = self.feature_model(img_tensor, training=False)
            tape.watch(conv_outputs)
            x = conv_outputs
            for layer in self.head_layers:
                x = layer(x, training=False)
            class_score = x[:, class_index]

        grads = tape.gradient(class_score, conv_outputs)
        if grads is None:
            raise RuntimeError("Grad-CAM gradient computation returned None.")

        # Channel-wise global average pooling of gradients
        pooled_grads = tf.reduce_mean(grads, axis=(0, 1, 2))

        # Weighted combination of feature maps + ReLU
        conv_map = conv_outputs[0]
        heatmap = tf.linalg.matvec(conv_map, pooled_grads)
        heatmap = tf.nn.relu(heatmap).numpy()

        max_val = float(np.max(heatmap))
        if max_val > 1e-8:
            heatmap = heatmap / max_val
        else:
            heatmap = np.zeros_like(heatmap, dtype=np.float32)

        return heatmap


def apply_jet_colormap(heatmap_2d: np.ndarray) -> np.ndarray:
    """
    Maps a [0, 1] float32 2D heatmap to an RGB uint8 array using a Jet colormap.
    Implemented in pure NumPy to avoid extra runtime dependencies.
    """
    v = np.clip(heatmap_2d, 0.0, 1.0)
    r = np.clip(1.5 - np.abs(4.0 * v - 3.0), 0.0, 1.0)
    g = np.clip(1.5 - np.abs(4.0 * v - 2.0), 0.0, 1.0)
    b = np.clip(1.5 - np.abs(4.0 * v - 1.0), 0.0, 1.0)
    rgb = np.stack([r, g, b], axis=-1)
    return (rgb * 255.0).astype(np.uint8)


def generate_gradcam_visualizations(
    extractor: GradCAMExtractor,
    preprocessed_array: np.ndarray,
    original_image: Image.Image,
    class_index: int,
    output_root: Path,
    record_id: str,
    overlay_alpha: float = 0.45,
) -> dict:
    """
    Generates and saves Grad-CAM heatmap and overlay PNGs for the given image.
    Returns relative URL paths under /generated.
    """
    heatmap_small = extractor.compute_heatmap(preprocessed_array, class_index)

    orig_rgb = original_image.convert("RGB")
    target_size = (orig_rgb.width, orig_rgb.height)

    # Resize normalized heatmap smoothly to original image dimensions
    heatmap_uint8 = (np.clip(heatmap_small, 0.0, 1.0) * 255.0).astype(np.uint8)
    heatmap_resized = Image.fromarray(heatmap_uint8, mode="L").resize(
        target_size, resample=Image.Resampling.BILINEAR
    )
    heatmap_norm = np.asarray(heatmap_resized, dtype=np.float32) / 255.0

    colored_array = apply_jet_colormap(heatmap_norm)
    heatmap_pil = Image.fromarray(colored_array, mode="RGB")
    overlay_pil = Image.blend(orig_rgb, heatmap_pil, alpha=overlay_alpha)

    heatmaps_dir = output_root / "gradcam" / "heatmaps"
    overlays_dir = output_root / "gradcam" / "overlays"
    heatmaps_dir.mkdir(parents=True, exist_ok=True)
    overlays_dir.mkdir(parents=True, exist_ok=True)

    heatmap_path = heatmaps_dir / f"{record_id}.png"
    overlay_path = overlays_dir / f"{record_id}.png"

    heatmap_pil.save(heatmap_path, format="PNG")
    overlay_pil.save(overlay_path, format="PNG")

    return {
        "available": True,
        "record_id": record_id,
        "target_layer": extractor.target_layer_name,
        "heatmap_url": f"/generated/gradcam/heatmaps/{record_id}.png",
        "overlay_url": f"/generated/gradcam/overlays/{record_id}.png",
    }
