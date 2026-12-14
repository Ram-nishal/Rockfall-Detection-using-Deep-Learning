# RockGuard AI — Rockfall Detection using Deep Learning

An AI-powered rockfall prediction and early-warning dashboard built with React, Vite, and **in-browser deep learning inference** via ONNX Runtime Web.

## Features

- **Client-Side Deep Learning (Zero Backend Required):** Runs the trained MobileNetV2 rockfall classification model (`rockfall_model.onnx`) directly in the browser using `onnxruntime-web` (WebAssembly).
- **3-Class Slope Risk Classification:** Classifies uploaded or sample slope images into **Safe**, **Warning**, or **High Risk** with per-class probability scores.
- **Multi-Factor Risk Fusion:** Combines ML slope risk (65%), live rainfall impact from Open-Meteo (20%), and nearby seismic activity from the USGS Earthquake feed (15%) into a unified safety decision (**SAFE**, **WARNING**, or **EVACUATE**).
- **Risk Trend & Alert History:** Tracks recent risk scores in an interactive chart and logs evacuation alerts.

## Local Development

```bash
npm install
npm run dev
```

## Production Build

```bash
npm run build
npm run preview
```

## GitHub Pages Deployment

This repository includes `.github/workflows/deploy.yml` configured for GitHub Pages.
Enable **Settings → Pages → Source: GitHub Actions** in your repository, and every push to `main` will automatically build and deploy the static site.
