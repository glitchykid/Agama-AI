# Render Ready for static props

Render Ready takes an editable Agama prop through presentation setup, a local preview comparison and a full-resolution render. It produces a new folder containing `Presentation.png`, `Presentation.blend` and `RenderReport.json`. A turntable also includes a numbered PNG sequence in `frames/`. The output is suitable for further art direction.

## Create a presentation

1. Install the extension ZIP and open the Agama AI tab in the 3D Viewport sidebar. In Object Mode choose **Render Ready**.
2. Choose **Selected Agama asset** and select any part of an Agama prop. To model and present in a single run, choose **Create from dimensional brief** with the paired demo server, or **Create with Autonomous AI** with a configured language-model server. Enter the port, pairing token and prompt. The dimensional solver accepts the example below. The AI option sends the prompt and part measurements to the configured provider and uses the existing modeling cost limits. Presentation previews and HDRIs stay local. [Server setup](../backend/README.md)
3. Choose **Studio**, **Product** or **Cinematic**. The looks control camera elevation, focal length, backdrop, area-light power ratios and coloring. Choose the material finish. Expand **Surface, optics and presets** to set bevel segments, Catmull-Clark subdivision (0–2 levels), surface grain, light multiplier and aperture. A zero f-stop in the panel disables depth of field. **Source** carries over the base color, metallic value and roughness. Walnut, brass and glaze replace these with procedural finishes on the presentation copy.
4. Set width, height, render samples and the time limit. One frame creates a still. Larger frame counts produce a full camera orbit with 24 fps playback and no repeated last frame. The model and lights stay fixed. Choose an existing **Output directory**, then select **Create presentation**. **Cancel presentation** stops the current stage. Model creation follows the existing per-batch Undo workflow. Cancelling presentation leaves the modeled prop available.
5. Open the new folder displayed in the panel. The **Subject**, **Camera rig**, **Lighting** and **Stage** collections in the saved Blender scene can be edited independently. Use the Shader Editor to adjust the named grain and roughness nodes on each material. Press **F12** to render with edits. The source document keeps its original camera and lights.

Example dimensional brief:

```text
Mushroom table lamp: base cylinder 0.40x0.40x0.08 at 0,0,0.04; stem cylinder 0.085x0.085x0.49 at 0,0,0.325; shade cylinder 0.58x0.58x0.11 at 0,0,0.625; finial cylinder 0.10x0.10x0.05 at 0,0,0.705
```

**Save preset** records the numeric settings, look, surface finish and engine under a new name in the extension's local user directory. Type the same name and choose **Load preset** to reuse it across Blender documents. Each run requires a destination. Paths, HDRI permissions, credentials and prompts stay outside the preset.

## Local files and permissions

The default studio uses procedural lighting. An optional equirectangular Radiance RGBE `.hdr` must have a standard -Y +X header, 2:1 proportions, at most 4096 × 2048 pixels and at most 32 MiB. Supply the author and license and explicitly confirm permission to embed it. The worker packs the chosen image into the editable scene and records its credit and SHA-256 digest in the report. The user is responsible for checking the actual license and any redistribution conditions. No HDRI library or downloaded asset is bundled.

## Review and limits

The worker fits a camera to the subject bounds and renders a low-resolution subject preview using the chosen engine and lighting. It measures silhouette occupancy, centering, contact with the frame, median luminance, highlight clipping and tonal spread. One candidate adjusts framing for stills, light power, and roughness and fill when contrast is low. The same renderer produces a second preview. A candidate must improve the combined penalties by more than 0.015 with at most 0.006 regression per criterion. The report records both measurements, the decision and the retained version. The background is transparent for comparison and the final render includes a floor. These measurements do not assess artistic intent, semantic prompt fidelity or temporal flicker.

Cycles uses CPU rendering with two worker threads. EEVEE uses the graphics backend supported by the local Blender build. Both support the same authored scene. Use Cycles on a machine without a working EEVEE graphics context. Allowed output sizes are 64–2048 pixels per dimension, 1–128 samples, up to 96 frames and 300 million output pixel-samples per job plus two previews up to 192 pixels on the long side. The worker has a 30–1800 second wall-clock deadline, inherited source limits and a 350,000-triangle presentation limit. These are workload limits; runtime and memory use depend on Blender, the driver and the asset.

Input is a bounded snapshot of an Agama static prop with opaque constant Principled source materials. Curves and modifiers arrive as evaluated editable mesh copies. Original modeling history remains in the source document. Transparent, emissive and already layered source shaders require separate authoring. The worker creates a private temporary directory and publishes the package after success and a fresh source fingerprint check. Fatal worker errors, timeouts, source changes and cancellation discard temporary results.

## Reproduce the acceptance check

```sh
python -m pip install -r backend/requirements.txt
python scripts/check_blender.py --blender blender --render
python scripts/check_blender.py --blender blender --render --eevee
```

The first command after installation exercises Cycles with the installed ZIP and a disposable local planner. The second uses EEVEE for the cinematic turntable. The check generates the lamp from the dimensional brief, compares real preview pixels, renders a product still and an animated scene, opens the latter after removing the test HDRI, inspects its editable nodes and checks frame differences, cancellation, source isolation and preset round-tripping. Find the still, editable scene, report and turntable example under `dist/`. Native free-text model generation requires a separately configured provider.

Blender references cover the camera optics and environment lighting used in this workflow. [Cameras](https://docs.blender.org/manual/en/4.5/render/cameras.html) · [Cycles world settings](https://docs.blender.org/manual/en/4.5/render/cycles/world_settings.html)
