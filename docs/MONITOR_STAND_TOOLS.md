# Monitor-stand tools (100)

Tools for designing a 3D-printed monitor riser with drawers: parametric building blocks,
print checks, design calculators, feature editing, assembly helpers and exports.
All of them use **millimetres** (the older tools use inches). Axes: X = width,
Y = depth (front at the smaller Y), Z = height.

The modelling tools install a Feature Studio named "MCP Library" in the document on
first use (`install_mcp_library` updates it) and add its custom features to the Part
Studio, so every block stays editable with `set_feature_parameters`.

## Modelling library (generated "MCP Library" Feature Studio, millimetres) (36)

| Tool | Description |
|------|-------------|
| `create_add_box` | Add a box joined to parts (or as a new part if no partIds), e.g. stops, lips, spacers |
| `create_alignment_pins` | Cut aligned holes across a joint plane (e.g. after create_split_for_print_bed) and optionally create matching pins, so the pieces of a long riser line up when glued |
| `create_box` | Create a solid box (mm), optionally centred on x/y and with rounded vertical edges |
| `create_cable_cutout` | Cut one rounded slot for cables (mm), e.g. in the back wall; x/y/z = slot centre |
| `create_cable_hole` | Cut one round cable pass-through hole (e.g. 30 mm grommet) through a deck or back wall |
| `create_chamfer_edges_by_filter` | Chamfer edges chosen by a rule (same filters as create_fillet_edges_by_filter); a bottom chamfer of ~0.4 mm counters elephant's foot on printed parts |
| `create_compartment_dividers` | Add divider walls inside a tray or drawer (mm), dividing the interior into cols x rows |
| `create_counterbore_holes` | Cut counterbored holes for socket head screws (ISO 4762); sizes come from the screw size unless given |
| `create_countersunk_holes` | Cut 90° countersunk holes for flat head screws (ISO 10642) |
| `create_cylinder` | Create a solid cylinder (mm) from a base point along +/-X, +/-Y or +/-Z |
| `create_device_slot` | Cut an angled groove into a deck that holds a phone or tablet (mm, lean-back angle) |
| `create_drawer` | Create one drawer that fits an opening (mm): opening's front-bottom-left corner x/y/z and its size; the drawer is smaller by 'clearance' on every side |
| `create_drawer_cabinet` | Create a drawer cabinet / monitor stand with drawers (mm): an outer housing split into cols x rows cells with dividers; cells marked D in cellTypes get a fitted drawer (clearance, wall, bottom, front, grip notch/hole), F cells stay open compartments. pullOut shows the drawers pulled out |
| `create_drawer_handle` | Add a bar handle on a drawer front (front face at y, handle sticks out towards -Y) |
| `create_drawer_rails` | Add a pair of guide rails, symmetric about x, for a drawer to run on (mm) |
| `create_drawer_stop` | Add a small bump that stops a drawer from sliding out (default 10 x 3 x 1.2 mm, centred on x/y, bottom at z) |
| `create_fillet_edges_by_filter` | Fillet edges of parts chosen by a rule (ALL, VERTICAL, HORIZONTAL, TOP, BOTTOM, FRONT, BACK, CONVEX, CONCAVE) that is re-evaluated whenever the model changes, so it survives parameter edits. excludeBottom keeps the print-bed edges sharp |
| `create_foot_pockets` | Cut four round recesses into the bottom face for self-adhesive rubber feet |
| `create_grid_copy` | Copy parts in a 3-D grid (mm spacing), e.g. several identical drawers |
| `create_grip_cutout` | Cut a finger grip into a drawer front (mm): NOTCH = half-round notch with z at the top edge, HOLE = round finger hole with z at its centre, SLOT = horizontal slot |
| `create_heat_insert_holes` | Cut holes for brass heat-set threaded inserts (M2..M5, standard short inserts) |
| `create_holes` | Cut a grid of simple, counterbored or countersunk holes (mm) |
| `create_label_recess` | Cut a shallow rectangular recess for a label on a drawer front (default 50 x 15 x 0.6 mm, direction +Y into the front) |
| `create_magnet_pockets` | Cut blind pockets for round magnets (e.g. drawer catches); pocket = magnet size + tolerance |
| `create_monitor_riser` | Create a monitor riser (mm): top deck on two side legs, optional centre leg, back wall and cable cutout at the back of the deck. x = centre, y = front edge, z = floor |
| `create_pen_tray` | Cut a round-bottomed pen groove into the top of a deck (mm) |
| `create_raised_rim` | Add a raised rim around the top face of parts so items cannot slide off (mm) |
| `create_rect_pocket` | Cut rectangular pockets or through cutouts with corner radius in a grid (mm); x/y/z = centre on the surface |
| `create_ribs` | Add stiffening ribs below a deck (mm) so it carries a monitor without sagging; z is the deck underside, ribs grow downwards |
| `create_screw_bosses` | Add cylindrical screw bosses with a pilot or heat-set insert hole (mm); 'insert' picks hole and boss sizes for M2..M5 inserts |
| `create_split_for_print_bed` | Split parts into equal pieces no longer than the print bed (mm) along X, Y or Z |
| `create_tray` | Create an open-top tray/box with wall and bottom thickness and rounded corners (mm) |
| `create_ventilation_slots` | Cut a grid of rounded ventilation slots (mm); x/y/z = centre of the first slot |
| `create_vesa_holes` | Cut a VESA mounting hole pattern (75, 100, 200 or 100x200) centred on x/y/z |
| `install_mcp_library` | Create or update the 'MCP Library' Feature Studio in a workspace |
| `list_mcp_library_features` | List the parametric features of the MCP Library with their parameters (mm) |

## 3D-print analysis (15)

| Tool | Description |
|------|-------------|
| `check_drawer_fit` | Check how a drawer sits in its housing: gap to the housing to the left/right (X), back (+Y), top and bottom (Z), minimum distance, and whether they touch or interfere |
| `check_overhangs` | Find down-facing surfaces steeper than the printable overhang angle (default 45° from vertical) in the current orientation (Z up), excluding the faces on the print bed |
| `check_part_clearances` | Minimum distance between every pair of parts; lists pairs closer than the required clearance (e.g. 0.3-0.6 mm for printed drawers), touching or interfering |
| `check_part_collisions` | Detect parts in a Part Studio that overlap (interfere) rather than just touch, e.g. a drawer that is larger than its opening |
| `check_print_bed_fit` | Check whether each part fits the printer's build volume in some axis-aligned orientation, and how many pieces an oversized part needs |
| `check_small_features` | Find edges shorter and faces smaller than what the printer can resolve (default 0.4 mm / 0.2 mm²), e.g. slivers left by booleans or tiny gaps |
| `check_stability` | Tipping check for a free-standing stand: centre of mass (parts + optional monitor load), footprint, tipping angle and the horizontal push at the top that tips it over each edge |
| `check_wall_thickness` | Measure wall thickness behind planar faces (ray from the face centre inwards) and list walls thinner than a minimum, e.g. 2 extrusion widths (0.8 mm) or a structural limit |
| `estimate_print_material` | Estimate filament weight, length and cost per part from its volume and surface (shell thickness + infill) |
| `find_edges` | Find edge IDs of parts by rule (ALL, VERTICAL, HORIZONTAL, TOP, BOTTOM, FRONT, BACK, CONVEX, CONCAVE) and length range, e.g. for create_fillet or create_chamfer |
| `find_faces` | Find face IDs of parts by normal direction (+X..-Z), planarity and area, e.g. the top face to sketch on or the front faces of drawers |
| `get_part_dimensions` | Bounding-box size (X x Y x Z mm), position, volume and surface area of every part |
| `get_part_volumes` | Volume, surface area and estimated weight of parts for a given density (g/cm³) and fill fraction (1 = solid) |
| `get_topology_summary` | Count faces, edges and vertices per part and the face types (plane, cylinder, ...) |
| `suggest_print_orientation` | For each part, compare the six axis-aligned resting sides by bed contact area, overhang area and height, and recommend the best one |

## Design calculators (no Onshape call) (13)

| Tool | Description |
|------|-------------|
| `calc_bed_split` | How many pieces a long part (e.g. a 600 mm riser) needs for the print bed, piece length and cut positions from the start |
| `calc_drawer_layout` | Compute cell, drawer and usable inner sizes (W x D x H mm) and volume for a cabinet with cols x rows drawers, before modelling it (same rules as create_drawer_cabinet) |
| `calc_monitor_load` | Estimate the load on the riser from the monitor sizes (typical panel weights) or given weights, with a safety factor for design |
| `calc_monitor_riser_height` | Ergonomic monitor riser height: the top edge of the screen should be slightly below eye level |
| `calc_print_cost` | Filament weight, length and cost from a part volume and surface (e.g. from get_part_volumes), for shells plus infill |
| `calc_print_fit` | Printed-part fit sizes for a nominal dimension: PRESS, TIGHT, SNUG, SLIDING (drawers, lids), FREE or LOOSE; gives hole/slot and pin sizes |
| `calc_rib_stiffness` | Compare a plain deck with the same deck plus ribs: stiffness gain and extra material |
| `calc_screw_holes` | Hole sizes for a metric screw in printed parts: clearance, pilot (self-tapping), counterbore, countersink, and the heat-set insert hole and boss |
| `calc_shelf_deflection` | Sag and bending stress of a riser deck carrying a monitor (simply supported beam), optionally with ribs underneath |
| `calc_storage_volume` | Usable volume of a drawer interior and which common items lie flat in it (A4, A5, A6, CD case, Post-it pad) |
| `calc_tipping_stability` | Quick tipping check from footprint, centre-of-mass height and mass (no model needed); use check_stability for the real geometry |
| `calc_unit_convert` | Convert lengths between mm, cm, m, in and ft (Onshape tools of this server use inches for the older tools and mm for the monitor-stand tools) |
| `calc_vesa_pattern` | Hole coordinates of a VESA pattern (75, 100, 200, 100x200) around a centre point and the screw size |

## Feature Studios and feature editing (13)

| Tool | Description |
|------|-------------|
| `add_custom_feature` | Insert a feature defined in a Feature Studio of the same workspace (e.g. a custom 'Monitorstaender' feature) into a Part Studio |
| `create_feature_studio` | Create a Feature Studio, optionally with FeatureScript code (from 'code' or a local 'filePath') |
| `delete_features` | Delete several Part Studio features at once (later features referencing them may fail) |
| `duplicate_feature` | Copy an existing Part Studio feature (same type and parameters) to the end of the feature list, optionally with changed parameter values |
| `find_features` | Find Part Studio features by (part of) their name and/or feature type, returning IDs |
| `get_feature_parameters` | Show all parameters of a Part Studio feature (IDs and current values/expressions), e.g. of a custom 'Monitorstaender' feature, before changing them |
| `get_feature_states` | List all features of a Part Studio with type, suppression and regeneration status (OK, WARNING, ERROR, INFO), with problems first |
| `get_feature_studio_source` | Read the FeatureScript source of a Feature Studio; optionally save it to a local file |
| `get_feature_studio_specs` | List the features a Feature Studio exports and their parameters (IDs, kinds, units), as needed for add_custom_feature |
| `list_feature_studios` | List the Feature Studios (FeatureScript files) of a workspace |
| `set_feature_parameters` | Change parameters of an existing Part Studio feature, e.g. {spalten: 3, wand: 5} on a custom drawer feature or {depth: '40 mm'} on an extrude |
| `set_feature_studio_source` | Replace the FeatureScript source of a Feature Studio with 'code' or a local file |
| `set_features_suppressed` | Suppress or unsuppress several Part Studio features at once (e.g. to compare variants) |

## Variables, configurations and tabs (8)

| Tool | Description |
|------|-------------|
| `copy_element` | Copy a tab (e.g. a Part Studio or Feature Studio) into a document's workspace, from the same or another document, for variants such as 'Monitorständer V3' |
| `create_part_studio_variable` | Add a #variable feature to a Part Studio (e.g. wall = '4 mm', cols = '3'); later features can use it in expressions such as '#wall * 2' |
| `get_configuration` | Show the configuration inputs of a Part Studio or assembly (lists, checkboxes, quantities) with their options and defaults |
| `get_document_history` | Recent changes of a workspace (time, description, microversion), newest first |
| `get_variable_value` | Evaluate a #variable as the Part Studio sees it at the end of its feature list (value with units), e.g. to check what a formula resolves to |
| `list_variable_studios` | List the Variable Studios of a workspace (shared #variables) |
| `rename_element` | Rename a tab (Part Studio, assembly, Feature Studio, ...) of a document |
| `set_variables` | Set several Variable Studio variables at once, e.g. {breite: '500 mm', spalten: '3'}; one update, so dependent features rebuild only once |

## Assemblies (7)

| Tool | Description |
|------|-------------|
| `create_assembly_from_part_studio` | Create an assembly and insert every part of a Part Studio as its own instance (ready for mates, e.g. drawers sliding in the cabinet) |
| `delete_assembly_feature` | Delete an assembly feature such as a mate or mate connector (IDs from get_assembly_features) |
| `duplicate_assembly_instance` | Insert more instances of the same part as an existing instance, each moved by (dx, dy, dz) mm from the previous one (e.g. several identical drawers) |
| `export_assembly_bom_csv` | Save the bill of materials of an assembly as a CSV file (semicolon separated, opens in Excel/LibreOffice) |
| `insert_part_studio_parts` | Insert parts of a Part Studio into an existing assembly, one instance per part (all parts or the given IDs) |
| `list_assembly_instances` | List the instances of an assembly with IDs, part IDs, source element, fixed and suppressed state |
| `translate_instances` | Move assembly instances by dx/dy/dz in mm (relative), e.g. to pull drawers out for a screenshot |

## Export (8)

| Tool | Description |
|------|-------------|
| `copy_features` | Copy features (by ID, in order) from one Part Studio to another in the same workspace, e.g. to reuse a custom drawer feature |
| `export_all_parts_stl` | Download every part (or the given ones) as its own STL file named after the part, into a local folder, ready to load into the slicer |
| `export_features_json` | Save the complete feature list of a Part Studio as JSON (backup, diff between versions, or input for copy_features) |
| `export_part_stl` | Download parts as one binary STL file in millimetres (for the slicer) |
| `export_print_kit` | One-stop export for printing: every part as STL in a folder plus a summary.txt with sizes and filament estimates per part |
| `export_screenshots` | Render a Part Studio from several views (iso, front, back, left, right, top, bottom) and save PNGs into a folder, e.g. for documentation |
| `export_to_file` | Export a Part Studio or one part to STEP, IGES, Parasolid, OBJ, GLTF, ... and save the file locally (waits for Onshape's translation, up to 2 minutes) |
| `export_variables_json` | Save the variables of a Variable Studio (name, expression, type) as JSON |
