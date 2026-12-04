Procedural 3D mesh runtime marker.

This directory exists so the local 3D manifest resolves to an installed runtime without
downloading any model weights. The current implementation builds simple primitives
(box, sphere, cylinder, cone, torus, crystal) from the prompt, writes them as GLB, and
renders a PNG preview. A learned image-to-3D runtime is planned as Phase 4 of
docs/creative-3d-roadmap.md.
