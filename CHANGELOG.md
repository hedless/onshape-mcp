# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- 100 monitor-stand tools (millimetres) in `onshape_mcp/extended`, see
  `docs/MONITOR_STAND_TOOLS.md`:
  - `library.py` / `library_fs.py` (36): parametric building blocks as custom features of a
    generated "MCP Library" Feature Studio (cabinet with drawers, drawer, riser, tray, holes,
    inserts, magnets, VESA, slots, grips, handles, rails, stops, ribs, dividers, rule-based
    fillets/chamfers, bed split with alignment pins, grid copy). All 24 FeatureScript
    features were verified live in an evaluation context.
  - `printing.py` (15): print analysis (bed fit, overhangs, orientation, filament, wall
    thickness, small features, clearances, collisions, drawer fit, stability).
  - `calc.py` (13): design calculators (riser height, drawer layout, deflection, tipping,
    fits, screw holes, VESA, bed split, units).
  - `studio.py` (13), `config.py` (8), `assembly_more.py` (7), `exporting.py` (8):
    Feature Studio editing, feature parameters, variables, configurations, tabs, assembly
    helpers, STL/STEP/print-kit/screenshot/BOM exports.
- `get_api_usage` tool: the client counts every Onshape API call per endpoint, so usage
  against the plan quota (2,500 calls/year on the free plan) is visible.

### Changed

- Translation polling (`export_to_file`) backs off from 1 s to 10 s between status checks
  instead of polling every second: about 14 instead of up to 120 API calls per export.
- Print analysis tools (`get_part_dimensions`, `check_overhangs`, ...) read the part names
  inside the FeatureScript evaluation: one API call instead of two (falls back to two if
  the combined script is rejected).
- The MCP Library namespace is cached in `~/.onshape-mcp/library_namespaces.json`
  (override with `ONSHAPE_MCP_CACHE_DIR`), so the first library tool after a server
  restart no longer spends 2-4 calls on Feature Studio checks.
- Read cache in `OnshapeClient`: GET requests and FeatureScript evaluations within a document
  are reused for 2 minutes (`ONSHAPE_MCP_CACHE_TTL`, 0 = off) until this server changes the
  document (any other POST or DELETE to it). Translation status polls and requests without a
  document are never cached. `get_api_usage` reports cache hits and can clear the cache
  (after edits in the Onshape UI).
- `set_features_suppressed` reads the feature list once and chains the updates on the
  returned microversion: N + 1 instead of 2 N API calls.
- `export_screenshots` renders up to 3 views concurrently.
- `OnshapeClient.get_bytes` for binary downloads (auth only sent to the Onshape host).
- `create_sketch_text`: text sketches in Onshape fonts (OpenSans, RobotoSlab,
  AllertaStencil), also as a `text` entity in `create_sketch`. Text and font are sent
  as entity parameters; plain `text`/`fontName` fields are silently dropped by Onshape.
  Verified live: raised and engraved text on a part face.
- 30 tools in the new `onshape_mcp/extended` package, registered through a small tool
  registry with shared error handling (Onshape error messages are passed through):
  - Sketch/feature: `create_sketch` (multi-entity, any plane, face or construction plane),
    `create_sketch_polygon`, `create_sketch_slot`, `create_transform`, `create_rotate_part`,
    `create_delete_bodies`, `create_offset_face`, `create_split_part`, `set_rollback`.
  - Analysis (FeatureScript): `get_edges`, `get_faces`, `measure_distance`,
    `check_part_studio_errors`.
  - Parts: `get_part_properties`, `set_part_properties`, `set_part_appearance`,
    `set_part_material` (via a generated "MCP material" feature, so mass properties work).
  - Documents: `rename_document`, `copy_document`, `delete_document`, `list_workspaces`,
    `create_workspace`, `create_version`, `list_versions`, `delete_element`.
  - Assembly/variables: `delete_assembly_instance`, `update_assembly_feature`,
    `get_assembly_mass_properties`, `get_assembly_bom`, `delete_variable`.
- `scripts/live_test_tools30.py`: live test of all 30 tools (verified on 2026-12-01).

- `create_shell`: hollow a part by removing faces (open shell) or as a closed hollow body,
  inward or outward, thickness optionally driven by a variable.
- `create_mirror`: mirror parts (new part or added to the source) or features across the
  Front/Top/Right plane or a planar face.
- `create_offset_plane`: construction plane offset from a default plane or a planar face.
- `update_feature`: suppress, unsuppress and/or rename an existing Part Studio feature.
- `get_mass_properties`: volume, surface area, mass, centroid and principal inertia per part
  (mass, centroid and inertia need an assigned material).
- `create_planar_mate`, `create_ball_mate`, `create_parallel_mate` assembly mates.
- `scripts/live_test_extended.py`: live smoke test of the new tools against cad.onshape.com.
  All of them were verified live on 2026-11-30.

## [0.4.0] - 2026-09-10

Every feature-creation tool had been rejected by the Onshape API since mid-2026, and a fresh
install had been broken by `mcp` 2.x. This release makes the server work again. All seven
builders, the new extrude option, and both pattern tools were verified live against
cad.onshape.com on 2026-09-10.

### Fixed

- All seven feature builders (extrude, revolve, fillet, chamfer, linear pattern, circular
  pattern, boolean) send payloads the current Onshape API accepts: the invalid
  `libraryRelationType: "NONE"` field is gone; revolve uses `fullRevolve`/`angle` with an
  explicit `bodyType`; feature patterns use `instanceFunction`, `directionOne` and `axis`;
  boolean is `booleanBodies` with `operationType` values `UNION`/`SUBTRACTION`/`INTERSECTION`
  and `keepTools`. (#25 by @LT-SpArK, fixing #18 reported by @candera; also #19, #20, #24)
- `create_thicken` wraps its payload in `BTFeatureDefinitionCall-1406` like every other
  builder, so it no longer fails with "Could not resolve type id 'BTMFeature-134'". (#25, #24)
- `create_extrude` and `create_thicken` report the real feature ID instead of `unknown`. (#25)
- World Y and Z were swapped in the new revolve/pattern axis helper: a Y axis line was drawn
  on the Front plane (whose vertical is world Z) and the linear-pattern direction faces were
  crossed. (#25 follow-up)
- `create_document` defaults to a public document. Free Onshape accounts reject private ones
  with HTTP 409 "Free accounts only allow access to public documents", so creation had never
  worked on a free account.
- Shaded-view screenshots decode the flat `images` list the API actually returns (the
  OpenAPI schema says list-of-lists) and scale the model to fit the image (`pixelSize=0`). (#30)
- `get_variables` and `set_variable` work against Variable Studios: the API returns
  variable-table groups (each with a `variables` array) rather than a flat list, and
  `setVariables` requires a `type` per entry and replaces the whole table. `set_variable` now
  merges into the existing variables and infers `LENGTH`/`ANGLE`/`ANY` from the expression's
  units. (resolves the defect behind #22 by @candera)

### Added

- `oppositeDirection` on `create_extrude`, mirroring thicken. (#23 by @candera)
- `capture_part_studio_screenshot` and `capture_assembly_screenshot`: render the current
  geometry to PNG, returned inline as an image and optionally saved to disk. Accepts the six
  named views, `iso`, or a raw 12-number view matrix. (#30, originally #27 by @WoodlandTools)
- `reapplyFeatures` on `create_linear_pattern` and `create_circular_pattern` (Onshape's
  "Reapply features"), for when the patterned body was modified by a later fillet, chamfer or
  boolean and the pattern fails with `PATTERN_SWITCH_TO_PER_INSTANCE`.
- Regression test asserting no builder emits `libraryRelationType: "NONE"`. (#29, from #19
  by @candera)
- `create_variable_studio`: create a Variable Studio, whose variables are shared across the
  document and referenced as `#name`.
- `scripts/run-with-creds.sh`: launch the server with credentials decrypted from a gpg file,
  for editor integrations where environment variables are awkward. (from #22 by @candera)

### Changed

- Revolve and circular pattern create a construction-line sketch (`_Axis X`/`Y`/`Z`) through
  the origin and use its edge as the axis, because Onshape exposes no queryable origin axis.
  This adds two API calls per revolve or circular pattern. (#25)
- `mcp` is pinned to `>=1.2,<2`; 2.x removed the low-level server decorators this project
  is built on. Fixes #21. (#28)
- Lint rules are pinned explicitly to `E4, E7, E9, F` so CI no longer changes with each ruff
  release. (#28)
- `uv.lock` refreshed (it had been missing `loguru`); code formatted with `ruff format`;
  `coverage.json` no longer tracked.

### Known gaps

- The batch FeatureScript builders and the constrained-polygon sketch tool on
  `feature/batch-featurescript` are not part of this release.

## [0.3.0] - 2026-03-02

### Added

- Slider and cylindrical mates, mate connectors, and motion limits for revolute, slider and
  cylindrical mates.
- Mate connectors rewritten to use face-based geometry queries.
- `get_body_details` (face IDs, surface types, normals), `get_assembly_features`, and
  `elementId` on `get_assembly`.
- Offset support on the mate tools.
- Assembly workflow guide and cabinet assembly example.

### Fixed

- Limit parameter IDs for slider and revolute mates.
- Body-details case bug.

## [0.2.0] - 2026-02-24

### Added

- Assembly management tools: `create_assembly`, `add_assembly_instance`, `transform_instance`,
  `create_fastened_mate`, `create_revolute_mate`.
- Assembly positioning tools and interference detection.
- Expanded sketch geometry tools: `create_sketch_circle`, `create_sketch_line`,
  `create_sketch_arc`.
- Part Studio feature tools: `create_fillet`, `create_chamfer`, `create_revolve`,
  `create_linear_pattern`, `create_circular_pattern`, `create_boolean`, `delete_feature`.
- FeatureScript tools: `eval_featurescript`, `get_bounding_box`.
- Export tools: `export_part_studio`, `export_assembly`.
- API modules: `AssemblyManager`, `ExportManager`, `FeatureScriptManager`.
- Builders: `BooleanBuilder`, `ChamferBuilder`, `FilletBuilder`, `MateConnectorBuilder`,
  `MateBuilder`, `LinearPatternBuilder`, `CircularPatternBuilder`, `RevolveBuilder`.
- Knowledge base example: parametric bracket walkthrough.

### Fixed

- Occurrence transform API format; full circles drawn as two semicircular arcs; live-testing
  bugs in variables, sketches, search, and POST handling.

## [0.1.0] - 2026-02-20

### Added

- Onshape API client with OAuth and API key authentication
- Document management tools: `list_documents`, `get_document`, `create_document`
- Part Studio tools: `list_part_studios`, `create_part_studio`, `get_features`, `add_feature`
- Assembly tools: `list_assemblies`, `get_assembly_definition`, `add_assembly_instance`, `add_mate_connector`, `add_assembly_mate`
- Auto-load `.env` from package directory
- CI pipeline with multi-OS/Python matrix testing
- 80%+ test coverage requirement

[Unreleased]: https://github.com/hedless/onshape-mcp/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/hedless/onshape-mcp/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/hedless/onshape-mcp/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/hedless/onshape-mcp/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/hedless/onshape-mcp/releases/tag/v0.1.0
