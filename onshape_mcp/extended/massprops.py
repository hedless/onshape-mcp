"""Formatting of Onshape mass property responses (Part Studio and Assembly)."""

from typing import Any


def format_mass_properties(result: dict) -> str:
    """Render the massproperties response per part in mm / cm³ / g."""

    def first(values: Any) -> float | None:
        return values[0] if isinstance(values, list) and values else None

    bodies = result.get("bodies", {})
    if not bodies:
        return "No parts with mass properties found."
    lines = ["Mass properties:"]
    for part_id, body in bodies.items():
        lines.append(f"\nPart {part_id}:")
        volume = first(body.get("volume"))
        if volume is not None:
            lines.append(f"  Volume: {volume * 1e6:.3f} cm³ ({volume / 0.0254**3:.4f} in³)")
        area = first(body.get("periphery"))
        if area is not None:
            lines.append(f"  Surface area: {area * 1e4:.3f} cm²")
        mass = first(body.get("mass"))
        if body.get("hasMass") and mass is not None:
            lines.append(f"  Mass: {mass * 1000:.3f} g")
        else:
            lines.append("  Mass: n/a (no material assigned)")
        centroid = body.get("centroid") or []
        if not body.get("hasMass"):
            # Onshape reports a mass-weighted centroid, all zeros without a material.
            lines.append("  Centroid: n/a (needs a material)")
        elif len(centroid) >= 3:
            cx, cy, cz = (c * 1000 for c in centroid[:3])
            lines.append(f"  Centroid: ({cx:.3f}, {cy:.3f}, {cz:.3f}) mm")
        inertia = body.get("principalInertia")
        if body.get("hasMass") and isinstance(inertia, list) and len(inertia) >= 3:
            lines.append(
                "  Principal inertia: "
                + ", ".join(f"{v * 1e6:.4f}" for v in inertia[:3])
                + " kg·mm²"
            )
    return "\n".join(lines)
