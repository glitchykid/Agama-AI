# Artwork provenance

All four images in `public/work/` depict Agama project fixtures. They contain no customer assets, third-party models, downloaded textures or HDR environments.

| Image | Source and presentation |
| --- | --- |
| `dagger-studio.webp` | The Phase 01 offline demonstration in `addon/agama_ai/provider.py`. Its structured plan ran through `execution.execute_plan` in Blender 4.5.16 LTS. This editorial Cycles still uses the four original meshes, the original assigned materials and the existing guard bevel. A camera, area lights and studio backdrop were supplied for the website. |
| `dagger-topology.webp` | The same four parts and orthographic camera. The editorial clay view traces polygon edges from the evaluated meshes, including the guard bevel. Both dagger images are 1320 × 990. The offline fixture is deterministic. |
| `lamp-product.webp` | A WebP encoding of the actual 480 × 360 `dist/Presentation.png` from the installed-extension Render Ready acceptance workflow. The four-part lamp came from the dimensional brief in `tests/blender_render.py`. The pipeline selected a measured presentation refinement and produced the still using Cycles, a procedural glaze and 12 samples. The companion `dist/RenderReport.json` records 5,376 evaluated triangles. |
| `diagnostic-sheet.png` | The original 512 × 128 `dist/diagnostic-sheet.png` from `tests/blender_agent.py`. Left to right, the four orthographic views show a dimensional shelf in front clay, side clay, material and wire views. |

Rebuild the lamp and diagnostics with the installed Blender checks in the root README using `--render` and `--agent brief`. The website includes curated stills so a checkout can build without Blender. Review the images again when the referenced fixtures or presentation change.
