# Visual review

## Run a review

Build and install the extension and pair the local server using the [installation](../README.md#build-and-install) and [pairing instructions](../backend/README.md#pair-a-local-blender-session). In Object Mode open **3D Viewport → N → Agama AI**.

1. Choose **Dimensional brief** for the local geometry and silhouette checks, or **Autonomous AI** for the configured multimodal provider. For the latter, select a vision-capable Chat Completions model on the server and set both input and output token rates. The same model must accept planning requests, image inputs and JSON output.
2. Enable **Share diagnostic images for this task**. Choose **Detailing** to review finished details or **First batch** to catch early blockout errors. Select an optional local reference PNG. A front view on a plain background works best for numerical silhouette comparison.
3. Enter the request and press **Send and Generate**. The report identifies the checkpoint it reviewed, its measured discrepancies, and any model suggestions with evidence and concrete recommendations. The next planning decision receives this report alongside current geometry. Later checkpoints may already have corrected the reported defect.

## What is shared

The checkbox starts off and resets on submission. The paired local server receives four 128 × 128 RGB views, plus one resized reference if selected, once per opted-in task. The image file is limited to 8 MiB, 4 megapixels and 4096 pixels per side. The client composites alpha, preserves the aspect ratio and serializes only pixels. The server rejects arbitrary image URLs, extra views and incorrect buffer lengths.

**Dimensional brief** processes the evidence on the paired server. **Autonomous AI** sends in-memory PNGs, prompt, part targets and scoped measurements to the endpoint configured by the developer. OpenAI and compatible endpoints use labeled Chat Completions image blocks at low detail. Image inputs require the provider's own data-handling terms to be reviewed before commercial use. [Image API guide](https://developers.openai.com/api/docs/guides/images-vision)

Only the local helper sees the evaluated triangles used for rasterization. It reads a private, short-lived IPC file and removes it. No original file names, source PNG metadata, blend files, unrelated scene objects or camera views enter the image payload. The service keeps the critique in the short-lived task state. Images are processed in memory. The built-in tests use synthetic references.

## Diagnostic views

| View | Evidence |
| --- | --- |
| Front clay | X/Z outline, part placement and proportions |
| Side clay | Y/Z outline, thickness and depth relationships |
| Three-quarter material | Flat-shaded surface using basic color, roughness and metallic values |
| Three-quarter wire | Depth-tested edges of the evaluated triangle tessellation |

A CPU rasterizer fits three orthographic cameras to evaluated world-space triangles and uses fixed directional lighting. Cameras, clay overrides and the wire overlay exist only in the rasterizer. The extension samples the owned collection on Blender's main thread, releases temporary evaluated meshes and runs rasterization and HTTP in the helper. Capture is capped at 4,000 triangles, and rasterization has a four-second deadline. Exceeding a limit stops the task at its last applied modeling checkpoint. Blender supplies NumPy with the supported runtime.

Material previews approximate a directly connected Principled BSDF or use viewport color as a fallback. Procedural textures, transparency, scene lights, shadows, rendered composition and arbitrary shader graphs need a separate renderer evaluation. The wire image includes triangulation diagonals.

## Interpreting findings

The local evaluator checks declared targets against measured extents, part IDs, positions and geometric reflection. For mirrored targets it also measures reflected front silhouette overlap. A normalized foreground mask gives a translation- and uniform-scale-independent comparison to a frontal reference. Overlap below 78% flags a reference discrepancy. Foreground extraction expects a uniform background with a visible margin. Camera pose, occlusion and asymmetric decorative elements can affect these metrics.

The model can report up to four suggestions about shape, proportions, silhouette, missing details, material or style. Each includes a category, source view, observation and proposed change. Suggestions cannot execute tools, change frozen targets or bypass measured completion checks. The planner can adopt or disregard a suggestion in context. A review of one checkpoint does not certify the final asset.

The server admits at most one visual review within the existing eight rounds, 180-second task deadline and USD 0.20 estimated task budget. It reserves for prompt bytes, 4096 input tokens per view and up to 4096 output tokens, then accounts for reported usage including rejected critique text. Actual provider pricing and image tokenization vary. An acknowledged retry reuses the task result. The ordinary connection and rate-limit retry rules still apply.

## Reproduce the checks

```sh
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/check_blender.py --blender blender --planner demo --agent brief --ui
```

The Blender suite changes one support's scale on a three-part shelf, specifies a missing cap, measures the resulting asymmetric geometry and compares the distorted front silhouette with the original. It also submits a deliberately mismatched reference through the panel, verifies an unrelated object's position cannot affect the views and checks the actual recommendation text. The four-view sheet from the healthy shelf is written to `dist/diagnostic-sheet.png`.

For a credentialed acceptance run, configure the server as above, authorize the associated usage and run:

```sh
python scripts/check_blender.py --blender blender --agent live --vision
```

This submits the four Phase 03 live tasks and adds a visual review and synthetic reference to the first. Inspect the reported evidence and recommendations for semantic quality. Local tests exercise the real rasterizer and both adapters with recorded HTTP requests to a test transport. Live multimodal inference remains unverified without a configured provider.
