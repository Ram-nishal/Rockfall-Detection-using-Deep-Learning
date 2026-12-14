import * as ort from "onnxruntime-web/wasm";

const MODEL_URL = `${import.meta.env.BASE_URL}model/rockfall_model.onnx`;
const INPUT_SIZE = 224;

let sessionPromise = null;

/**
 * Configure ONNX Runtime Web for static hosting (GitHub Pages)
 * where SharedArrayBuffer/COOP/COEP headers are not available.
 */
ort.env.wasm.wasmPaths = `${import.meta.env.BASE_URL}ort/`;
ort.env.wasm.numThreads = 1;

/**
 * Lazily loads and caches the ONNX inference session.
 * @returns {Promise<ort.InferenceSession>}
 */
export async function loadRockfallModel() {
  if (!sessionPromise) {
    sessionPromise = ort.InferenceSession.create(MODEL_URL, {
      executionProviders: ["wasm"],
      graphOptimizationLevel: "all",
    }).catch((err) => {
      sessionPromise = null;
      throw err;
    });
  }
  return sessionPromise;
}

/**
 * Loads an image File/Blob or URL into an HTMLImageElement.
 * @param {Blob|string} source
 * @returns {Promise<HTMLImageElement>}
 */
function loadImage(source) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    const objectUrl = source instanceof Blob ? URL.createObjectURL(source) : null;

    img.onload = () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      resolve(img);
    };
    img.onerror = (err) => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      reject(err);
    };

    img.src = objectUrl || source;
  });
}

/**
 * Preprocesses an image to NHWC Float32 tensor [1, 224, 224, 3]
 * matching keras.applications.mobilenet_v2.preprocess_input: (pixel / 127.5) - 1.0
 * @param {HTMLImageElement} img
 * @returns {ort.Tensor}
 */
function preprocessImage(img) {
  const canvas = document.createElement("canvas");
  canvas.width = INPUT_SIZE;
  canvas.height = INPUT_SIZE;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(img, 0, 0, INPUT_SIZE, INPUT_SIZE);

  const { data } = ctx.getImageData(0, 0, INPUT_SIZE, INPUT_SIZE);
  const floatData = new Float32Array(INPUT_SIZE * INPUT_SIZE * 3);

  for (let i = 0, j = 0; i < data.length; i += 4, j += 3) {
    floatData[j] = data[i] / 127.5 - 1.0;
    floatData[j + 1] = data[i + 1] / 127.5 - 1.0;
    floatData[j + 2] = data[i + 2] / 127.5 - 1.0;
  }

  return new ort.Tensor("float32", floatData, [1, INPUT_SIZE, INPUT_SIZE, 3]);
}

/**
 * Runs client-side rockfall risk prediction on an image File, Blob, or URL.
 * Mirrors the threshold logic from rockguard-backend/main.py.
 * @param {Blob|string} imageSource
 * @returns {Promise<{ class: string, confidence: number, probabilities: { highRisk: number, safe: number, warning: number } }>}
 */
export async function predictRockfall(imageSource) {
  const [session, img] = await Promise.all([
    loadRockfallModel(),
    loadImage(imageSource),
  ]);

  const inputTensor = preprocessImage(img);
  const inputName = session.inputNames[0] || "input";
  const results = await session.run({ [inputName]: inputTensor });
  const outputName = session.outputNames[0] || "output";
  const probs = results[outputName].data;

  const high = Number(probs[0] ?? 0);
  const safe = Number(probs[1] ?? 0);
  const warning = Number(probs[2] ?? 0);

  let label = "Safe";
  let confidence = safe;

  if (high > 0.4) {
    label = "High Risk";
    confidence = high;
  } else if (warning > 0.4) {
    label = "Warning";
    confidence = warning;
  }

  return {
    class: label,
    confidence,
    probabilities: {
      highRisk: high,
      safe,
      warning,
    },
  };
}
