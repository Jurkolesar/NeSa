"""Required documentation templates, never evidence of work or switching authority."""

CHECKS = {
    "C1": "Authorized isolation verified",
    "C2": "Site safety briefing completed",
    "C3": "Weather cleared by site lead",
}
PROCEDURES = {
    "P-01": [
        "Find the damaged disc: count from the tower end, compare it with the drone photo, and say which disc it is.",
        "Replace that disc with the reserved insulator unit: seat the ball in the socket, fit a new split pin, and check the string hangs straight.",
        "Check every other disc for cracks or missing caps, then show the finished string to the camera for the report.",
    ],
    "P-02": [
        "Find the rusted fitting and judge the damage: surface rust only, or pitting and lost metal.",
        "Surface rust: wire-brush to bare metal and apply the zinc-rich coating from stock. Pitting or lost metal: do not coat it; report it for replacement.",
        "Check the bolts and clamps next to it for rust, then show the finished fitting to the camera for the report.",
    ],
    "P-03": [
        "Find the nest or the missing part and check for birds or eggs. If there are any, stop and report it.",
        "Remove the nesting material away from the conductors, or fit the missing part from stock.",
        "Check the clearance around the insulator and fittings, then show the result to the camera for the report.",
    ],
}


def safety_checks_on():
    """ELO_SAFETY_CHECKS=off skips the spoken checklist (demo setting). Reports say so."""
    import os

    return os.getenv("ELO_SAFETY_CHECKS", "on").strip().lower() != "off"
