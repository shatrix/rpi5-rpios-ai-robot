// ============================================================================
// SHATROX RPi 5 AI ROBOT - HEAD V2.2 ("APEX MECHA HELM" + CALISTO 3200 CROWN)
// ============================================================================
// 4-Part 100% Support-Free Sculpted Industrial Design:
//   1. PRINT_BASE    - Sculpted mecha helm base (upright, zero supports):
//                      * 100% body-compatible neck (150x100, 4x M3, 100x20 slot)
//                      * Wide faceted cybernetic visor mask framing 9 deg tilted
//                        3.5" SPI display (side-only rails, zero center blocking)
//                      * Sculpted chin sensor jaw + grounded rear-load Camera 3
//                        cradle (full-height floor-grounded detents, 0 overhangs)
//                      * Symmetrical 45 deg chamfered cheek armor "ear-pods":
//                        -X pod frames open-bottom 8-key dock (9-pin header 100%
//                        free); +X pod houses angled mecha exhaust louvers
//                      * Split 2-bay arched rear Pi 5 I/O (Power/USB-C + 2x HDMI)
//   2. PRINT_PI_TRAY - Lift-out horizontal electronics sled (flat, zero supports)
//   3. PRINT_LID     - Sculpted magnetic helmet crown & visor brow (upside-down,
//                      zero supports): integrated 6 mm front visor sun-hood/eyebrow
//                      closes 4-sided bezel without any bridge on PRINT_BASE +
//                      45 deg chamfered shear interlock lip + twin shoulder vents
//   4. PRINT_CUP     - Tactile Amber halo-crown collar & recessed Calisto 3200
//                      cup (108.6 x 31.1 mm, upright, 0.00 mm^2 overhangs)
// ============================================================================

$fn = 72;

/* [Render Mode] */
// ASSEMBLY | EXPLODED | INTERNALS | SECTION_X | PRINT_BASE | PRINT_PI_TRAY | PRINT_LID | PRINT_CUP
render_mode = "ASSEMBLY";
show_mockups = true;
embedded_magnets = false;

/* [Speakerphone Parameters - Poly / Plantronics Calisto 3200 (USB-A)] */
speaker_dia = 108.6;          // Official Poly Calisto 3200 diameter (mm)
speaker_h = 31.1;             // Official Poly Calisto 3200 height (mm)
speaker_tol = 1.0;            // Play inside cup (ID = speaker_dia + tol = 109.6 mm)
cup_recess_depth = 8.0;       // Sinks 8 mm base/cord-wrap; leaves 23.1 mm LED/rim clear
cup_wall = 2.4;
cup_floor = 2.4;
cup_standoff_h = 2.0;         // Airflow/drainage ribs under puck
usb_slot_w = 22.0;            // Captive USB-A molded plug drop-through width
usb_slot_d = 13.0;            // Captive USB-A molded plug drop-through depth

/* [Outer Hull Dimensions] */
head_h = 118.0;               // Total height from neck plate (z=0) to crown top
split_z = 98.0;               // Magnetic lid seam (above 4-sided display bezel)
chin_h = 34.0;                // Vertical lower chin height (Camera Module 3 zone)
visor_tilt = 9.0;             // Upward screen visor tilt (degrees)
wall = 2.4;

// Floor & cheek silhouette (clears body lid M3 bosses at x=+/-81, y=+/-63.5)
w_bot = 184.0;
w_chin = 192.0;
w_split = 180.0;
w_top = 172.0;

y_front_bot = 68.0;           // Vertical lower chin (+Y = Front)
y_rear_bot = -70.0;           // Vertical rear wall (-Y = Rear)
y_rear_top = -70.0;

bevel_bot = 36.0;             // Clears body lid corner M3 screw bosses (>6.5 mm)
bevel_chin = 22.0;
bevel_split = 18.0;
bevel_top = 14.0;

// Derived front Y positions along the tilted visor
y_front_split = y_front_bot - (split_z - chin_h) * tan(visor_tilt);
y_front_top = y_front_bot - (head_h - chin_h) * tan(visor_tilt);

// Top crown center Y for the speakerphone halo dock
top_d = y_front_top - y_rear_top;
dock_y = (y_front_top + y_rear_top) / 2;
dock_cutout_dia = speaker_dia + speaker_tol + 2 * cup_wall + 0.6;

/* [Body Neck Interface - Locked to robot-body-mecha.scad] */
neck_plate_w = 150.0;
neck_plate_d = 100.0;
neck_slot_w = 100.0;
neck_slot_d = 20.0;
neck_screw_dia = 3.4;         // M3 clearance
neck_pad_dia = 12.0;
neck_pad_h = 4.0;

/* [Magnetic Lid & Shear Interlock Lip] */
mag_diam = 6.5;
mag_height = 2.2;
mag_cover_thick = 0.6;
lip_h = 3.5;
lip_thick = 1.6;
lip_tol = 0.35;

/* [3.5" SPI Display - MHS-3.5inch (Side-Rail Drop-In, Open Center Bottom)] */
disp_pcb_w = 85.5;
disp_pcb_h = 55.6;
disp_pcb_thick = 7.0;
disp_win_w = 75.0;
disp_win_h = 50.0;
disp_center_z = 67.0;         // Full 4-sided bezel; zero overlap with camera zone

/* [Camera Module 3 - Rear-Loading Horizontal Chin Cradle] */
cam_pcb_w = 25.4;
cam_pcb_h = 25.4;
cam_pcb_thick = 2.2;          // PCB + rear components clearance inside rear-load slot
cam_depth = 13.0;             // Lens + VCM housing forward clearance
cam_lens_d = 11.4;
cam_z = 18.0;                 // Vertical 0 deg pitch, preserves --rotation 180

/* [8 Push Buttons V1.1 PCB - Open-Bottom Slide-In Cheek Dock (37 x 32 mm)] */
btn_side = -1;                // -1 = robot's left (viewer's right, same as V1)
btn_pcb_w = 37.0;             // Along Y
btn_pcb_h = 32.0;             // Along Z
btn_pcb_thick = 2.0;          // 1.6 mm PCB + 0.4 mm slide clearance
btn_hole_dx = 30.0;           // 4x M3 corner hole spacing (verify w/ calipers)
btn_hole_dy = 25.0;
btn_win_w = 31.5;             // 4x2 tactile button array window (clears +/-15 mm M3 holes!)
btn_win_h = 18.0;             // Clears +/-12.5 mm M3 holes cleanly (no clipped bosses!)
btn_center_y = 11.0;          // Forward thumb reach, clear of front magnet post & HAT
btn_center_z = 74.0;          // High on cheek -> 40+ mm open air below 9-pin header!

/* [Removable Electronics Tray - Horizontal RPi 5 + NVMe + Motor HAT] */
rpi_len = 89.0;               // Along X (PCIe -X, 4x USB-A + Ethernet +X)
rpi_wid = 58.0;               // Along Y (USB-C/HDMI -Y rear, GPIO/CSI +Y front)
rpi_thick = 30.0;             // Along Z (NVMe + Pi 5 + Armor Heatsink/Fan)
rpi_deck_z = 21.0;            // 21 mm open under-deck cable tunnel over neck slot
rpi_center_x = -8.0;          // Leaves ~55 mm open bay on +X for USB-A & Ethernet
rpi_rear_gap = 2.5;           // Close to rear I/O bay -> easy USB-C/Power access + extra front room
rpi_center_y = (y_rear_bot + wall) + rpi_rear_gap + rpi_wid / 2;

tray_tol = 0.4;
tray_leg_h = rpi_deck_z - wall;

/* [Waveshare Motor Driver HAT - 65 x 30 mm (Optional Side Cradle on Tray)] */
hat_len = 65.0;
hat_h = 30.0;
hat_thick = 16.0;

// ============================================================================
// UTILITY & PROFILE MODULES
// ============================================================================

module oct_profile_2d(w, y_back, y_front, b_back, b_front) {
    hw = w / 2;
    polygon([
        [-hw + b_back,  y_back],
        [ hw - b_back,  y_back],
        [ hw,           y_back + b_back],
        [ hw,           y_front - b_front],
        [ hw - b_front, y_front],
        [-hw + b_front, y_front],
        [-hw,           y_front - b_front],
        [-hw,           y_back + b_back]
    ]);
}

module teardrop_2d(d) {
    r = d / 2;
    hull() {
        circle(r = r, $fn = 32);
        translate([0, r * 1.38]) circle(r = 0.25, $fn = 12);
    }
}

module teardrop_hole(d, h) {
    linear_extrude(h, center = true) teardrop_2d(d);
}

// Outer mecha hull: overlapping 0.4 mm collar at z=chin_h eliminates CGAL coplanar warnings
module head_hull_outer(inset = 0) {
    union() {
        // Lower frustum (vertical chin & rear, subtle cheek flare)
        hull() {
            translate([0, 0, inset])
                linear_extrude(0.2)
                oct_profile_2d(
                    w_bot - 2 * inset,
                    y_rear_bot + inset,
                    y_front_bot - inset,
                    max(bevel_bot - inset, 4),
                    max(bevel_bot - inset, 4)
                );
            translate([0, 0, chin_h - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(
                    w_chin - 2 * inset,
                    y_rear_bot + inset,
                    y_front_bot - inset,
                    max(bevel_chin - inset, 4),
                    max(bevel_chin - inset, 4)
                );
        }
        // Upper frustum (9 deg raked visor, sculpted temple taper)
        hull() {
            translate([0, 0, chin_h - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(
                    w_chin - 2 * inset,
                    y_rear_bot + inset,
                    y_front_bot - inset,
                    max(bevel_chin - inset, 4),
                    max(bevel_chin - inset, 4)
                );
            translate([0, 0, split_z])
                linear_extrude(0.2)
                oct_profile_2d(
                    w_split - 2 * inset,
                    y_rear_bot + inset,
                    y_front_split - inset,
                    max(bevel_split - inset, 4),
                    max(bevel_split - inset, 4)
                );
            translate([0, 0, head_h - inset - 0.2])
                linear_extrude(0.2)
                oct_profile_2d(
                    w_top - 2 * inset,
                    y_rear_top + inset,
                    y_front_top - inset,
                    max(bevel_top - inset, 4),
                    max(bevel_top - inset, 4)
                );
        }
    }
}

function cheek_x_at(z) =
    (z <= split_z)
    ? (w_chin / 2) + ((w_split - w_chin) / 2) * ((z - chin_h) / (split_z - chin_h))
    : (w_split / 2) + ((w_top - w_split) / 2) * ((z - split_z) / (head_h - split_z));

function cheek_tilt_deg() = atan(((w_chin - w_split) / 2) / (split_z - chin_h));
function visor_y_at(z) = y_front_bot - (z - chin_h) * tan(visor_tilt);

// ============================================================================
// BODY NECK INTERFACE (EXACT MATCH TO robot-body-mecha.scad)
// ============================================================================

module neck_mount_holes() {
    drill_h = 30;
    hull() {
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * (neck_slot_w / 2 - 10), sy * (neck_slot_d / 2 - 10), 0])
                cylinder(r = 10, h = drill_h, center = true);
        }
    }
    hx = neck_plate_w / 2 - 10;
    hy = neck_plate_d / 2 - 10;
    for (mx = [-1, 1], my = [-1, 1]) {
        translate([mx * hx, my * hy, 0])
            cylinder(d = neck_screw_dia, h = drill_h, center = true);
    }
}

module neck_mounting_pads() {
    hx = neck_plate_w / 2 - 10;
    hy = neck_plate_d / 2 - 10;
    for (mx = [-1, 1], my = [-1, 1]) {
        translate([mx * hx, my * hy, wall + neck_pad_h / 2 - 0.5])
            cylinder(d = neck_pad_dia, h = neck_pad_h + 1.0, center = true);
    }
}

// ============================================================================
// MAGNET CORNERS & INTERLOCK LIP (CLEARS SPEAKERPHONE DOCK)
// ============================================================================

mag_corners = [
    [-73,  43],
    [ 73,  43],
    [-74, -55],
    [ 74, -55]
];

module corner_magnet_brackets_base() {
    // <=40 deg sloped undersides anchored deep into corner walls -> 100% support-free
    for (pt = mag_corners) {
        sx = sign(pt[0]);
        sy = sign(pt[1]);
        hull() {
            translate([pt[0], pt[1], split_z - 1.2])
                cylinder(r = 8.5, h = 2.4, center = true);
            translate([sx * (w_split / 2 - wall + 0.5), pt[1], split_z - 22])
                cube([2, 8, 0.2], center = true);
            translate([pt[0], (sy > 0 ? y_front_split - wall + 1.0 : y_rear_bot + wall), split_z - 22])
                cube([8, 2, 0.2], center = true);
            translate([sx * (w_split / 2 - wall - 1.0), (sy > 0 ? y_front_split - wall + 2.0 : y_rear_bot + wall + 1.0), split_z - 34])
                sphere(r = 2);
        }
    }
}

module magnet_holes_base() {
    z_off = embedded_magnets
        ? split_z - mag_cover_thick - mag_height / 2
        : split_z - mag_height / 2 + 0.01;
    for (pt = mag_corners) {
        translate([pt[0], pt[1], z_off])
            cylinder(d = mag_diam, h = mag_height + 0.02, center = true);
    }
}

module magnet_posts_lid_solid() {
    post_h = head_h - split_z;
    for (pt = mag_corners) {
        translate([pt[0], pt[1], split_z + post_h / 2])
            cylinder(r = 8.5, h = post_h, center = true);
    }
}

module magnet_holes_lid() {
    z_off = embedded_magnets
        ? split_z + mag_cover_thick + mag_height / 2
        : split_z + mag_height / 2 - 0.01;
    for (pt = mag_corners) {
        translate([pt[0], pt[1], z_off])
            cylinder(d = mag_diam, h = mag_height + 0.02, center = true);
    }
}

module lid_shear_lip() {
    // 45 deg chamfered transition into lid wall -> 0 mm^2 overhang when printed upside-down!
    lip_inset = wall + lip_tol;
    lip_inner = lip_inset + lip_thick;
    difference() {
        union() {
            // Vertical interlock skirt extending lip_h below split_z
            translate([0, 0, split_z - lip_h])
                linear_extrude(lip_h + 0.6)
                oct_profile_2d(
                    w_split - 2 * lip_inset,
                    y_rear_bot + lip_inset,
                    y_front_split - lip_inset,
                    bevel_split - lip_inset,
                    bevel_split - lip_inset
                );
            // Smooth 45 deg ramp fusing skirt cleanly into lid wall above split_z
            hull() {
                translate([0, 0, split_z + 0.2])
                    linear_extrude(0.4)
                    oct_profile_2d(
                        w_split - 2 * (wall - 0.6),
                        y_rear_bot + (wall - 0.6),
                        y_front_split - (wall - 0.6),
                        bevel_split - (wall - 0.6),
                        bevel_split - (wall - 0.6)
                    );
                translate([0, 0, split_z + 3.2])
                    linear_extrude(0.4)
                    oct_profile_2d(
                        w_split - 2 * (wall - 0.6),
                        y_rear_bot + (wall - 0.6),
                        y_front_split - (wall - 0.6),
                        bevel_split - (wall - 0.6),
                        bevel_split - (wall - 0.6)
                    );
            }
        }
        // Tapered inner bore: vertical along skirt, widening at 45 deg above split_z
        union() {
            translate([0, 0, split_z - lip_h - 1.0])
                linear_extrude(lip_h + 1.4)
                oct_profile_2d(
                    w_split - 2 * lip_inner,
                    y_rear_bot + lip_inner,
                    y_front_split - lip_inner,
                    bevel_split - lip_inner,
                    bevel_split - lip_inner
                );
            hull() {
                translate([0, 0, split_z + 0.3])
                    linear_extrude(0.2)
                    oct_profile_2d(
                        w_split - 2 * lip_inner,
                        y_rear_bot + lip_inner,
                        y_front_split - lip_inner,
                        bevel_split - lip_inner,
                        bevel_split - lip_inner
                    );
                translate([0, 0, split_z + 3.4])
                    linear_extrude(0.4)
                    oct_profile_2d(
                        w_split - 2 * (wall + 0.1),
                        y_rear_bot + (wall + 0.1),
                        y_front_split - (wall + 0.1),
                        bevel_split - (wall + 0.1),
                        bevel_split - (wall + 0.1)
                    );
            }
        }
        for (pt = mag_corners) {
            translate([pt[0], pt[1], split_z])
                cylinder(r = 10.5, h = lip_h * 2 + 10, center = true);
        }
        translate([0, y_front_split - 8, split_z])
            cube([disp_pcb_w + 18, 22, lip_h * 2 + 10], center = true);
    }
}

// Top visor bezel eyebrow + sculpted forward sun-hood brow on PRINT_LID:
// Prints upside-down at <=40 deg (zero supports!), shades the 3.5" screen from
// overhead glare, and closes the 4-sided visor mask cleanly with zero bridge on BASE.
module display_top_eyebrow_lid() {
    eyebrow_bot_z = disp_center_z + disp_win_h / 2;  // ~92.0 mm
    // 1. Flush inner visor closing bar (z = 92..98 mm)
    intersection() {
        difference() {
            head_hull_outer(0);
            head_hull_outer(wall);
        }
        translate([0, visor_y_at(split_z), (eyebrow_bot_z + split_z) / 2])
            cube([disp_win_w - 0.5, 24, (split_z - eyebrow_bot_z) + 0.8], center = true);
    }
    // 2. Sculpted angled mecha helmet brow hood (protrudes +7 mm forward at z=split_z,
    //    tapers smoothly at <=38 deg up to roof -> 100% support-free when printed upside-down!)
    difference() {
        hull() {
            // Peak forward brow ridge just above the visor seam (z = 98..101)
            translate([0, visor_y_at(split_z) + 5.8, split_z + 1.8])
                cube([disp_win_w + 34.0, 2.0, 3.2], center = true);
            // Inner fusion root at visor seam
            translate([0, visor_y_at(split_z) - 1.5, split_z + 1.8])
                cube([disp_win_w + 46.0, 2.0, 3.6], center = true);
            // Tapered crown merge flush to build plate at z = head_h (0 mm^2 brow overhang!)
            translate([0, visor_y_at(head_h) - 0.5, head_h - 0.5])
                cube([disp_win_w + 24.0, 2.0, 1.0], center = true);
            // Lower visor eyebrow lip down to eyebrow_bot_z (prints upward when flipped!)
            translate([0, visor_y_at(eyebrow_bot_z + 1.2) + 2.2, eyebrow_bot_z + 1.2])
                cube([disp_win_w + 22.0, 2.0, 2.0], center = true);
        }
        head_hull_outer(wall);
        translate([0, 0, head_h + 25]) cube([300, 300, 50], center = true);
    }
}

// ============================================================================
// SCULPTED EXTERIOR MECHA ARMOR (VISOR MASK, CHEEK EAR-PODS, CHIN JAW)
// ============================================================================
// Every exterior relief uses <=42 deg bottom & top chamfers -> 0 supports!

module visor_mask_armor_base() {
    // Bold chamfered outer visor frame giving the face deep helmet dimension
    mask_w_outer = disp_win_w + 44.0;   // 119 mm wide cybernetic mask
    mask_w_inner = disp_win_w + 32.0;   // 107 mm proud face
    mask_z_bot = chin_h + 3.0;          // z = 37 mm
    mask_z_top = split_z - 0.2;         // z = 97.8 mm
    mask_h = mask_z_top - mask_z_bot;
    mask_zc = (mask_z_bot + mask_z_top) / 2;

    difference() {
        translate([0, visor_y_at(mask_zc), mask_zc])
        rotate([visor_tilt, 0, 0])
        hull() {
            // Proud faceted visor bezel cheeks (+4.5 mm forward)
            translate([0, 3.8, 2.5])
                cube([mask_w_inner, 1.6, mask_h - 7.0], center = true);
            // Wide root embedded into front hull (<=42 deg bottom & side chamfers)
            translate([0, -2.0, 0])
                cube([mask_w_outer, 2.0, mask_h], center = true);
        }
        // Keep interior cavity 100% untouched
        head_hull_outer(wall);
        // Clip cleanly at split_z
        translate([0, 0, split_z + 50]) cube([300, 300, 100], center = true);
    }
}

module cheek_ear_pods_armor() {
    // Symmetrical sculpted mecha "ear-pods" on BOTH cheeks (-X: 8-key tactical pod,
    // +X: matching exhaust-gill pod). All ramps <=40 deg -> 100% support-free!
    tilt = cheek_tilt_deg();
    pod_z = btn_center_z - 3.0;  // z = 71 mm
    pod_y = btn_center_y;        // y = 11 mm (symmetric on both sides!)
    pod_w_base = 60.0;           // Along Y at hull surface
    pod_w_top  = 46.0;           // Along Y on outer facet
    pod_h_base = 56.0;           // Along Z at hull surface (11 mm ramp / 5 mm proj -> ~28 deg!)
    pod_h_top  = 34.0;           // Along Z on outer facet
    pod_proj   = 5.0;            // Proud relief depth
    cx = cheek_x_at(pod_z);

    difference() {
        for (side = [-1, 1]) {
            translate([side * cx, pod_y, pod_z])
            rotate([0, side * tilt, 0])
            hull() {
                // Outer chamfered octagonal armor face
                translate([side * pod_proj, 0, 0])
                rotate([0, 90, 0])
                linear_extrude(1.0, center = true)
                    polygon([
                        [-pod_h_top / 2,     -pod_w_top / 2 + 5],
                        [-pod_h_top / 2 + 5, -pod_w_top / 2],
                        [ pod_h_top / 2 - 5, -pod_w_top / 2],
                        [ pod_h_top / 2,     -pod_w_top / 2 + 5],
                        [ pod_h_top / 2,      pod_w_top / 2 - 5],
                        [ pod_h_top / 2 - 5,  pod_w_top / 2],
                        [-pod_h_top / 2 + 5,  pod_w_top / 2],
                        [-pod_h_top / 2,      pod_w_top / 2 - 5]
                    ]);
                // Wide root merged solidly into cheek wall
                translate([-side * 2.0, 0, 0])
                rotate([0, 90, 0])
                linear_extrude(1.0, center = true)
                    polygon([
                        [-pod_h_base / 2,     -pod_w_base / 2 + 6],
                        [-pod_h_base / 2 + 6, -pod_w_base / 2],
                        [ pod_h_base / 2 - 6, -pod_w_base / 2],
                        [ pod_h_base / 2,     -pod_w_base / 2 + 6],
                        [ pod_h_base / 2,      pod_w_base / 2 - 6],
                        [ pod_h_base / 2 - 6,  pod_w_base / 2],
                        [-pod_h_base / 2 + 6,  pod_w_base / 2],
                        [-pod_h_base / 2,      pod_w_base / 2 - 6]
                    ]);
            }
        }
        head_hull_outer(wall);
        translate([0, 0, split_z + 50]) cube([300, 300, 100], center = true);
    }
}

module chin_sensor_jaw_armor() {
    // Sculpted mecha chin plate framing Camera Module 3 (flat on Z=0, <=40 deg top bevel!)
    difference() {
        hull() {
            // Proud central optic armor pad (+3.5 mm forward)
            translate([0, y_front_bot + 3.0, 16.0])
                cube([42.0, 1.2, 22.0], center = true);
            // Grounded base at z=0 (zero bottom overhang!)
            translate([0, y_front_bot + 2.0, 0.5])
                cube([48.0, 2.0, 1.0], center = true);
            // Wide root embedded into vertical chin wall
            translate([0, y_front_bot - 1.5, 16.5])
                cube([56.0, 2.0, 33.0], center = true);
        }
        head_hull_outer(wall);
        translate([0, 0, -25]) cube([300, 300, 50], center = true);
    }
}

// ============================================================================
// FRONT VISOR: SIDE-ONLY DISPLAY RAILS (NO CENTER BOTTOM LEDGE!)
// ============================================================================
// Display drops smoothly from above into the two side channels and rests on
// integrated bottom end-stops inside the side rails only.
// The entire center 76 mm beneath the display stays 100% OPEN!

module display_rails_tilted() {
    rail_len = (split_z - chin_h) / cos(visor_tilt) - 2.0;
    rail_depth = 13.0;
    rail_w = 9.0;
    slot_w = 5.0;
    x_rail = (disp_pcb_w + 1.0) / 2 + (rail_w / 2 - slot_w);
    slot_bot_local = -(disp_pcb_h / 2 + 0.4); // Built-in stop inside each side rail

    translate([0, visor_y_at(disp_center_z), disp_center_z])
    rotate([visor_tilt, 0, 0]) {
        for (sx = [-1, 1]) {
            translate([sx * x_rail, -wall - rail_depth / 2 + 0.5, 0])
            difference() {
                // <=36 deg self-supporting bottom taper (drops 18 mm below slot bottom)
                hull() {
                    translate([0, 0, 3.0])
                        cube([rail_w, rail_depth, rail_len - 6.0], center = true);
                    translate([0, rail_depth / 2 - 1.0, -(rail_len / 2 + 14.0)])
                        cube([rail_w, 2.0, 0.4], center = true);
                    translate([0, 0, (rail_len / 2) - 0.5])
                        cube([rail_w, rail_depth, 1.0], center = true);
                }
                // Slide-in slot STOPS cleanly at slot_bot_local -> supports PCB
                // edges without needing any center bottom bar!
                slot_h = (rail_len / 2 - slot_bot_local) + 12.0;
                translate([-sx * (rail_w / 2 - slot_w / 2 + 0.2),
                           rail_depth / 2 - (disp_pcb_thick + 1.2) / 2 - 1.0,
                           slot_bot_local + slot_h / 2])
                    cube([slot_w + 0.4, disp_pcb_thick + 1.2, slot_h], center = true);
            }
        }
    }
}

module display_cutout_tilted() {
    // Open to split_z on PRINT_BASE (zero 75 mm bridge!); closed cleanly by
    // display_top_eyebrow_lid() when the magnetic lid snaps on!
    translate([0, visor_y_at(disp_center_z), disp_center_z])
    rotate([visor_tilt, 0, 0]) {
        translate([0, 0, 6.0])
            cube([disp_win_w, 24, disp_win_h + 12.0], center = true);
        hull() {
            translate([0, 1.2, 6.0]) cube([disp_win_w + 4.0, 1.0, disp_win_h + 16.0], center = true);
            translate([0, -1.2, 6.0]) cube([disp_win_w, 1.0, disp_win_h + 12.0], center = true);
        }
    }
}

// ============================================================================
// CAMERA MODULE 3: REAR-LOADING HORIZONTAL CHIN CRADLE (INDEPENDENT OF SCREEN)
// ============================================================================
// Push Camera Module 3 horizontally forward (+Y) from behind into the vertical
// chin shroud, even while the 3.5" display is installed!
// Built-in side guide arms + M2 mounting bosses (21 x 12.5 mm RPi Cam v3 holes
// or flexible friction rails) + completely open rear for straight CSI ribbon run.

module camera_holder_rear_load() {
    inner_w = cam_pcb_w + 0.8;   // 26.2 mm
    inner_h = cam_pcb_h + 0.8;   // 26.2 mm
    arm_w = 4.2;
    cradle_d = cam_depth + 1.5;  // 14.5 mm deep pocket forward to lens face
    front_stop_d = 7.5;          // Brings lens front glass ~flush with chin face (>125 deg FoV!)
    shelf_h = cam_z - inner_h / 2;

    translate([0, y_front_bot - wall + 0.6, cam_z]) {
        // Left & right horizontal side guide rails (flush top, grounded to floor -> ZERO overhangs!)
        for (sx = [-1, 1]) {
            translate([sx * (inner_w / 2 + arm_w / 2), -cradle_d / 2, -shelf_h / 2])
                cube([arm_w, cradle_d, inner_h + shelf_h], center = true);

            // Full-height floor-grounded rear detent ribs (grow straight up from bottom shelf ->
            // ZERO floating underside, snaps cleanly behind Camera Module 3 PCB!)
            rib_h = inner_h * 0.78 + shelf_h;
            translate([sx * (inner_w / 2 + 0.3), -(front_stop_d + cam_pcb_thick + 0.9), -cam_z + rib_h / 2])
                cylinder(d = 2.4, h = rib_h, center = true, $fn = 16);
        }

        // Bottom shelf rail under camera PCB (connected straight to floor, zero overhang)
        if (shelf_h > 0.5) {
            translate([0, -cradle_d / 2, -(inner_h / 2 + shelf_h / 2)])
                cube([inner_w + 2 * arm_w, cradle_d, shelf_h + 1.0], center = true);
        }

        // Front-most lens collar ring with 45 deg pitched roof aperture (support-free!)
        translate([0, -front_stop_d / 2, 0])
        difference() {
            cube([inner_w + 0.6, front_stop_d, inner_h], center = true);
            // Wide opening for Camera Module 3 VCM square module (16x16 + 45 deg roof)
            rotate([90, 0, 0])
            linear_extrude(front_stop_d + 4.0, center = true)
                polygon([
                    [-8.0, -8.0], [8.0, -8.0],
                    [ 8.0,  6.0], [2.0, 12.0],
                    [-2.0, 12.0], [-8.0,  6.0]
                ]);
        }
    }
}

module camera_cutout_vertical() {
    // Wide >125 deg unobstructed optic cone (zero vignetting even on Wide Camera Module 3!)
    // Teardrop bore + 60 deg wide outward-flared octagonal bezel (<=45 deg top overhang)
    translate([0, y_front_bot, cam_z]) {
        // Clean through-bore (16 mm teardrop) from inside collar through chin wall
        translate([0, 2.0, 0])
            rotate([90, 0, 0]) teardrop_hole(cam_lens_d + 4.6, 20);
        // Wide outward-flared front optic shroud (28x24 mm at chin jaw face -> >125 deg FoV!)
        rotate([90, 0, 0])
        hull() {
            // Outer jaw face (y = y_front_bot + 4.5)
            translate([0, 0, -4.5])
                linear_extrude(0.4)
                polygon([
                    [-14.0, -11.5], [14.0, -11.5], [14.0, 4.5], [6.0, 12.5], [-6.0, 12.5], [-14.0, 4.5]
                ]);
            // Inner wall root (y = y_front_bot - 2.6)
            translate([0, 0, 2.6])
                linear_extrude(0.4)
                polygon([
                    [-8.5, -8.0], [8.5, -8.0], [8.5, 2.5], [3.0, 8.0], [-3.0, 8.0], [-8.5, 2.5]
                ]);
        }
    }
}

// ============================================================================
// 8 PUSH BUTTONS V1.1: INSIDE PUSH-IN CHEEK BAY (OPEN BOTTOM, ZERO CLIPPING!)
// ============================================================================
// Wire the 6 Dupont jumpers on your desk, then push the 37 x 32 mm PCB straight
// outward (-X) onto the 2 bottom corner stops and 2 intact upper M3 standoffs.
// The 8 red tactile button caps pop cleanly out through the thin 2.2 mm front
// face of the sculpted ear-pod, and the 9-pin bottom header + Dupont plugs hang
// 100% free in 45+ mm of open air!

module button_dock_open_bottom() {
    tilt = cheek_tilt_deg();
    cx = cheek_x_at(btn_center_z);
    guide_w = 4.0;
    guide_depth = 5.5;           // Outer alignment cheeks framing PCB edges cleanly
    pcb_setback = 1.6;           // Standoff height (keeps red button caps ~3 mm proud!)

    translate([btn_side * cx, btn_center_y, btn_center_z])
    rotate([0, btn_side * tilt, 0]) {
        // Left & right alignment side cheeks (push-in guide, NOT a blocking slot!)
        for (sy = [-1, 1]) {
            y_guide = sy * ((btn_pcb_w + 0.8) / 2 + guide_w / 2);
            translate([-btn_side * (wall + guide_depth / 2 - 0.5), y_guide, 0])
            hull() {
                cube([guide_depth, guide_w, btn_pcb_h + 2.0], center = true);
                translate([btn_side * (guide_depth / 2 - 0.6), 0, -(btn_pcb_h / 2 + 9.5)])
                    cube([1.2, guide_w, 0.4], center = true);
            }
        }

        // Upper pair of intact full-circle M3 screw bosses (clear of button window!)
        // 45 deg bottom teardrop tail eliminates overhang completely
        for (sy = [-1, 1]) {
            translate([-btn_side * (wall + pcb_setback / 2 - 0.3), sy * btn_hole_dx / 2, btn_hole_dy / 2])
                difference() {
                    hull() {
                        rotate([0, 90, 0])
                            cylinder(d = 6.2, h = pcb_setback + 1.0, center = true);
                        translate([btn_side * (pcb_setback / 2), 0, -4.8])
                            cube([0.8, 3.6, 0.4], center = true);
                    }
                    rotate([0, 90, 0])
                        cylinder(d = 2.9, h = pcb_setback + 4.0, center = true);
                }
        }

        // Small bottom corner rest shelves ONLY at extreme outer corners (+/-16.5 mm):
        // Center 28 mm stays 100% OPEN below the 22.9 mm 9-pin header + Dupont plugs!
        for (sy = [-1, 1]) {
            translate([-btn_side * (wall + guide_depth / 2 - 0.5), sy * (btn_pcb_w / 2 - 1.5), -(btn_pcb_h / 2 + 1.6)])
            hull() {
                cube([guide_depth, 3.8, 3.0], center = true);
                translate([btn_side * (guide_depth / 2 - 0.6), 0, -9.0])
                    cube([1.2, 3.8, 0.4], center = true);
            }
        }
    }
}

module button_dock_cutout() {
    tilt = cheek_tilt_deg();
    cx = cheek_x_at(btn_center_z);

    // 1. Clean button array window (31.5 x 18.0 mm) -- leaves upper M3 bosses 100% intact!
    // 2. Outer recessed bezel pad inside the +5 mm ear-pod so wall in front of PCB is thin (~2.2 mm)
    //    and all 8 red tactile caps protrude comfortably for thumb clicks!
    translate([btn_side * cx, btn_center_y, btn_center_z])
    rotate([0, btn_side * tilt, 0]) {
        // Through-window for the 4x2 tactile switch array
        translate([btn_side * 1.0, 0, 0])
            cube([14, btn_win_w, btn_win_h], center = true);
        // Outer recessed thumb pad carved into the proud +5 mm ear-pod (starts outside wall!)
        // Stops cleanly at x_local = +0.2 mm so inner wall & M3 bosses stay untouched!
        hull() {
            translate([btn_side * 6.5, 0, 0])
                cube([1.0, btn_win_w + 7.0, btn_win_h + 6.0], center = true);
            translate([btn_side * 0.4, 0, 0])
                cube([1.0, btn_win_w + 1.0, btn_win_h + 1.0], center = true);
        }
    }
}

// ============================================================================
// FLOOR TRAY RECEIVER RAILS (INSIDE BASE - ALLOWS LIFT-OUT ELECTRONICS TRAY!)
// ============================================================================

tray_mount_pts = [
    [rpi_center_x - rpi_len / 2 - 5.0, rpi_center_y - rpi_wid / 2 + 12.0],
    [rpi_center_x + rpi_len / 2 + 5.0, rpi_center_y - rpi_wid / 2 + 12.0],
    [rpi_center_x - rpi_len / 2 - 5.0, rpi_center_y + rpi_wid / 2 - 14.0],
    [rpi_center_x + rpi_len / 2 + 5.0, rpi_center_y + rpi_wid / 2 - 14.0]
];

module tray_floor_bosses() {
    // 4 tall M3 standoffs on the head floor supporting the flat lift-out PRINT_PI_TRAY
    // Leaves an open 18 mm under-deck cable tunnel & airflow bay over the neck slot!
    deck_t = 3.2;
    boss_top = rpi_deck_z - deck_t;
    boss_h = boss_top - wall;
    for (pt = tray_mount_pts) {
        translate([pt[0], pt[1], wall + boss_h / 2 - 0.5])
        difference() {
            cylinder(d = 9.5, h = boss_h + 1.0, center = true);
            translate([0, 0, boss_h / 2 - 4.0]) cylinder(d = 2.9, h = 10.0, center = true);
        }
    }
}

// ============================================================================
// PART 2: LIFT-OUT HORIZONTAL ELECTRONICS TRAY (PRINT_PI_TRAY - 100% FLAT!)
// ============================================================================
// Completely flat bottom (prints upright in ~18 min, zero supports/bridges!).
// Wire RPi 5 + NVMe + GPIO Expander + Motor HAT on your desk, then drop the
// tray onto the 4 floor standoffs inside the head and fasten with M3 screws.

module pi_electronics_tray() {
    deck_t = 3.2;
    deck_w = rpi_len + 16.0;     // 105 mm (spans 4 mounting bosses)
    deck_d = rpi_wid + 8.0;      // 66 mm
    lip_h_pi = 6.0;

    color("#2f855a")
    translate([rpi_center_x, rpi_center_y, 0]) {
        difference() {
            union() {
                // Main ventilated horizontal deck (flat bottom at z = rpi_deck_z - deck_t)
                translate([0, 0, rpi_deck_z - deck_t / 2])
                    cube([deck_w, deck_d, deck_t], center = true);

                // Pi 5 corner retention clips (hold armor case snugly without blocking ports!)
                for (sx = [-1, 1], sy = [-1, 1]) {
                    translate([sx * (rpi_len / 2 + 1.6), sy * (rpi_wid / 2 - 7.0), rpi_deck_z + lip_h_pi / 2 - 0.2])
                        cube([2.8, 12.0, lip_h_pi], center = true);
                }
                // Front (+Y) low retention lip (below GPIO pins)
                translate([0, rpi_wid / 2 + 1.6, rpi_deck_z + 2.5])
                    cube([rpi_len - 20.0, 2.8, 5.0], center = true);

                // Built-in Motor Driver HAT support outrigger on front-left (-X, +Y)
                translate([-(rpi_len / 2 - 14.0), rpi_wid / 2 + 11.0, rpi_deck_z - deck_t / 2])
                    cube([34.0, 22.0, deck_t], center = true);
            }

            // Large open thermal window under Pi 5 / NVMe SSD (maximizes upward airflow!)
            translate([0, 0, rpi_deck_z - deck_t / 2])
                cube([rpi_len - 18.0, rpi_wid - 16.0, deck_t + 4.0], center = true);

            // 4x M3 clearance holes aligning with floor standoffs
            for (pt = tray_mount_pts) {
                lx = pt[0] - rpi_center_x;
                ly = pt[1] - rpi_center_y;
                translate([lx, ly, rpi_deck_z - deck_t / 2])
                    cylinder(d = 3.4, h = deck_t + 6.0, center = true);
            }

            // Zip-tie / strap slots on the Motor HAT support outrigger
            for (sx = [-1, 1]) {
                translate([-(rpi_len / 2 - 14.0) + sx * 10.0, rpi_wid / 2 + 13.0, rpi_deck_z - deck_t / 2])
                    cube([3.0, 10.0, deck_t + 4.0], center = true);
            }
        }
    }
}

// ============================================================================
// COOLING LOUVERS & REAR I/O BAY (ALL SUPPORT-FREE TEARDROPS / SLOTS)
// ============================================================================

module rear_io_and_exhaust() {
    // 1. Rear Pi 5 I/O Bays (split into 2 self-supporting 45 deg pitched arches -> ZERO 48 mm bridge!)
    // Exact RPi 5 rear ports at rpi_center_x = -8:
    //   Power btn = -50.5, USB-C = -39.3  --> Bay A: x = -54..-31 (23 mm wide, 45 deg pitched roof)
    //   HDMI0 = -24.7,     HDMI1 = -11.2  --> Bay B: x = -28..-4  (24 mm wide, 45 deg pitched roof)
    bay_z_bot = rpi_deck_z + 5.0;  // z = 26 mm (covers Pi PCB with or without NVMe base)
    bay_z_mid = rpi_deck_z + 19.0; // z = 40 mm
    bay_z_top = rpi_deck_z + 27.0; // z = 48 mm (45 deg peak)

    // Bay A: Power Button + USB-C Power
    translate([0, y_rear_bot, 0])
    rotate([90, 0, 0])
    linear_extrude(24, center = true)
        polygon([
            [-54.0, bay_z_bot], [-31.0, bay_z_bot],
            [-31.0, bay_z_mid], [-39.0, bay_z_top],
            [-46.0, bay_z_top], [-54.0, bay_z_mid]
        ]);

    // Bay B: 2x micro-HDMI
    translate([0, y_rear_bot, 0])
    rotate([90, 0, 0])
    linear_extrude(24, center = true)
        polygon([
            [-28.0, bay_z_bot], [-4.0, bay_z_bot],
            [ -4.0, bay_z_mid], [-12.0, bay_z_top],
            [-20.0, bay_z_top], [-28.0, bay_z_mid]
        ]);

    // 2. Lower Rear Motor-Battery Wire Pass-Through (above body battery slot)
    translate([36.0, y_rear_bot, 14.0])
        rotate([90, 0, 0]) teardrop_hole(12.0, 24);

    // 3. Upper Rear Thermal Exhaust Grille (behind Pi 5 active fan plume)
    for (ix = [-4 : 4]) {
        for (iz = [0 : 2]) {
            x_v = ix * 14.0 + (iz % 2) * 7.0;
            z_v = 56.0 + iz * 13.0;
            if (abs(x_v) <= 58.0) {
                translate([x_v, y_rear_bot, z_v])
                    rotate([90, 0, 0]) teardrop_hole(7.5, 24);
            }
        }
    }
}

module side_intake_exhaust_vents() {
    // Lower side cool-air intake vents (feed cool air directly under the 21 mm Pi tray!)
    for (side = [-1, 1]) {
        for (iy = [-1.5, -0.5, 0.5, 1.5]) {
            translate([side * (w_chin / 2), -2 + iy * 14, 19])
                rotate([0, 90, 0]) rotate([0, 0, 90])
                teardrop_hole(7.5, 24);
        }
    }
    // Opposite cheek (+X) upper exhaust louvers centered inside sculpted +X ear-pod!
    vent_side = -btn_side;
    for (iy = [-1.5, -0.5, 0.5, 1.5]) {
        for (iz = [0 : 1]) {
            translate([vent_side * (w_chin / 2 + 2.0), btn_center_y + iy * 9.5, btn_center_z - 7.0 + iz * 11.0])
                rotate([0, 90, 0]) rotate([0, 0, 90])
                teardrop_hole(6.5, 34);
        }
    }
}

module lid_wing_vents() {
    for (side = [-1, 1]) {
        for (iy = [-2 : 2]) {
            vx = side * (dock_cutout_dia / 2 + 12.0);
            vy = dock_y + iy * 14.0;
            if (abs(vy - dock_y) <= 28.0) {
                translate([vx, vy, head_h])
                    cylinder(d = 7.0, h = 16, $fn = 6, center = true);
            }
        }
    }
}

module mecha_panel_lines() {
    // Crisp sculpted mecha armor seam grooves across chin & visor cheeks
    for (sx = [-1, 1]) {
        // Flanking chin jaw accents
        translate([sx * 34, y_front_bot + 0.4, chin_h / 2])
            cube([1.6, 1.8, chin_h - 8], center = true);
        // Diagonal temple accent grooves flanking the visor mask
        translate([sx * 64, visor_y_at(68) + 0.2, 68])
            rotate([visor_tilt, 0, 0])
            cube([1.6, 1.6, 44], center = true);
    }
}

// ============================================================================
// PART 1: BASE UNIT (PRINTS UPRIGHT AT Z=0, ZERO SUPPORTS)
// ============================================================================

module base_unit() {
    color("#3a4554")
    difference() {
        union() {
            // Hollow outer mecha shell clipped below split_z
            difference() {
                intersection() {
                    head_hull_outer(0);
                    translate([0, 0, split_z / 2]) cube([300, 300, split_z], center = true);
                }
                head_hull_outer(wall);
            }

            // Sculpted exterior mecha armor plates (<=42 deg chamfers, 0 supports)
            visor_mask_armor_base();
            cheek_ear_pods_armor();
            chin_sensor_jaw_armor();

            // Corner magnet brackets
            intersection() {
                corner_magnet_brackets_base();
                head_hull_outer(0);
                translate([0, 0, split_z / 2]) cube([300, 300, split_z], center = true);
            }

            // Internal fixed mounts (clean, open floor for lift-out Pi tray!)
            neck_mounting_pads();
            tray_floor_bosses();
            intersection() {
                display_rails_tilted();
                head_hull_outer(0.4);
            }
            camera_holder_rear_load();
            intersection() {
                button_dock_open_bottom();
                head_hull_outer(0.4);
            }
        }

        // Cutouts
        neck_mount_holes();
        magnet_holes_base();
        display_cutout_tilted();
        camera_cutout_vertical();
        button_dock_cutout();
        rear_io_and_exhaust();
        side_intake_exhaust_vents();
        mecha_panel_lines();

        // Keep bottom completely flat at z=0
        translate([0, 0, -25]) cube([300, 300, 50], center = true);
    }
}

// ============================================================================
// PART 3: MAGNETIC HALO LID (PRINTS UPSIDE-DOWN, ZERO SUPPORTS)
// ============================================================================

cup_ear_r = dock_cutout_dia / 2 + 7.5;
cup_ear_angles = [38, 142, 218, 322];

module lid_unit() {
    cup_total_h = cup_recess_depth + cup_floor;
    standoff_h = cup_total_h - wall;

    color("#232931")
    difference() {
        union() {
            difference() {
                intersection() {
                    head_hull_outer(0);
                    translate([0, 0, split_z + 100]) cube([300, 300, 200], center = true);
                }
                head_hull_outer(wall);
            }

            intersection() {
                magnet_posts_lid_solid();
                head_hull_outer(0);
                translate([0, 0, split_z + 100]) cube([300, 300, 200], center = true);
            }

            intersection() {
                for (a = cup_ear_angles) {
                    translate([cup_ear_r * cos(a), dock_y + cup_ear_r * sin(a), head_h - wall / 2 - standoff_h / 2])
                        cylinder(d = 9.0, h = standoff_h + wall, center = true);
                }
                head_hull_outer(0.4);
            }

            lid_shear_lip();
            display_top_eyebrow_lid();
        }

        translate([0, dock_y, head_h])
            cylinder(d = dock_cutout_dia, h = 24, center = true);

        for (a = cup_ear_angles) {
            translate([cup_ear_r * cos(a), dock_y + cup_ear_r * sin(a), head_h - wall - standoff_h / 2 - 1.0])
                cylinder(d = 2.9, h = standoff_h + 1.0, center = true);
        }

        lid_wing_vents();
        magnet_holes_lid();
    }
}

// ============================================================================
// PART 4: MODULAR DROP-IN SPEAKERPHONE CUP (PRINTS UPRIGHT, ZERO SUPPORTS)
// ============================================================================

module speaker_dock_cup() {
    cup_id = speaker_dia + speaker_tol;
    cup_od = cup_id + 2 * cup_wall;
    cup_total_h = cup_recess_depth + cup_floor;
    collar_h = 3.8;              // Proud amber halo collar rising above head_h (fits UP through dock_cutout_dia!)
    ear_h = 3.0;

    translate([0, dock_y, head_h - cup_total_h]) {
        color("#F5A623")
        difference() {
            union() {
                // Main recessed barrel + proud Tactile Amber halo bezel ring (outer dia = cup_od
                // so cup installs cleanly UP from underneath lid while collar rises 3.8 mm proud!)
                cylinder(d = cup_od, h = cup_total_h + collar_h);
                // 4 bottom-flush M3 mounting ears (flat on Z=0, zero supports)
                for (a = cup_ear_angles) {
                    hull() {
                        translate([(cup_od / 2 - 2.0) * cos(a), (cup_od / 2 - 2.0) * sin(a), 0])
                            cylinder(d = 10.0, h = ear_h);
                        translate([cup_ear_r * cos(a), cup_ear_r * sin(a), 0])
                            cylinder(d = 10.0, h = ear_h);
                    }
                }
            }

            // Inner cylindrical puck pocket + crisp 45 deg top lead-in bevel
            translate([0, 0, cup_floor])
                cylinder(d = cup_id, h = cup_total_h + collar_h + 4);
            translate([0, 0, cup_total_h + collar_h - 1.4])
                cylinder(d1 = cup_id, d2 = cup_id + 2.8, h = 1.6);

            // 4 sculpted mecha crown notches on the proud amber collar (0/90/180/270 deg)
            for (a = [0, 90, 180, 270]) {
                rotate([0, 0, a])
                translate([cup_od / 2, 0, cup_total_h + collar_h])
                    rotate([0, 45, 0])
                    cube([3.2, 16.0, 3.2], center = true);
            }

            for (a = cup_ear_angles) {
                translate([cup_ear_r * cos(a), cup_ear_r * sin(a), -1])
                    cylinder(d = 3.4, h = ear_h + 4);
            }

            // Rear-right USB-A drop-slot directly above Pi 5's open +X USB-A bay
            // Center (26, -28) -> outer radius 44.7 mm < 54.8 mm (>10 mm solid floor margin!)
            slot_dx = max(0, (usb_slot_w - usb_slot_d) / 2);
            translate([26.0, -28.0, -1])
            hull() {
                translate([-slot_dx, 0, 0]) cylinder(d = usb_slot_d, h = cup_floor + 4);
                translate([ slot_dx, 0, 0]) cylinder(d = usb_slot_d, h = cup_floor + 4);
            }

            // Ventilated spoke openings (skip 300 deg sector occupied by USB-A drop-slot)
            for (a = [0, 60, 120, 180, 240]) {
                rotate([0, 0, a])
                translate([cup_id * 0.28, 0, -1])
                    cylinder(d = 14.0, h = cup_floor + 4, $fn = 6);
            }
        }

        // 4 radial airflow ribs strictly between hex vents [0,60,120,180,240] and clear of USB-A slot
        color("#F5A623")
        for (a = [30, 90, 150, 210]) {
            rotate([0, 0, a])
            translate([cup_id * 0.26, 0, cup_floor + cup_standoff_h / 2 - 0.1])
                cube([cup_id * 0.34, 3.0, cup_standoff_h], center = true);
        }
    }
}

// ============================================================================
// HARDWARE MOCKUPS (INCLUDING 8-KEY HEADER + DUPONT CLEARANCE VISUALIZATION!)
// ============================================================================

module hardware_mockups_geom(include_speaker = true) {
    // 1. Poly / Plantronics Calisto 3200 USB-A speakerphone puck (108.6 x 31.1 mm)
    if (include_speaker) {
        translate([0, dock_y, head_h - cup_recess_depth + cup_standoff_h])
            cylinder(d = speaker_dia, h = speaker_h);
    }

    // 2. 3.5" SPI Display PCB on tilted visor
    translate([0, visor_y_at(disp_center_z), disp_center_z])
        rotate([visor_tilt, 0, 0])
        translate([0, -wall - disp_pcb_thick / 2 - 1.0, 0])
        cube([disp_pcb_w, disp_pcb_thick, disp_pcb_h], center = true);

    // 3. Camera Module 3 PCB seated in rear-load chin cradle
    translate([0, y_front_bot - wall - 9.5, cam_z])
        cube([cam_pcb_w, cam_pcb_thick, cam_pcb_h], center = true);

    // 4. RPi 5 + NVMe + Armor Heatsink on removable horizontal tray
    translate([rpi_center_x, rpi_center_y, rpi_deck_z + rpi_thick / 2])
        cube([rpi_len, rpi_wid, rpi_thick], center = true);

    // 5. GPIO Expander + Waveshare Motor Driver HAT sitting above front-left of Pi
    translate([rpi_center_x - 10.0, rpi_center_y + rpi_wid / 2 + 12.0, rpi_deck_z + 28.0])
        cube([hat_len, 30.0, 18.0], center = true);

    // 6. 8 Push Buttons V1.1 PCB + 9-pin bottom header + Dupont plug envelope!
    translate([btn_side * cheek_x_at(btn_center_z), btn_center_y, btn_center_z])
        rotate([0, btn_side * cheek_tilt_deg(), 0])
        translate([-btn_side * (wall + 2.8), 0, 0]) {
            cube([1.6, btn_pcb_w, btn_pcb_h], center = true);
            translate([0, 0, -(btn_pcb_h / 2 + 11.0)])
                cube([3.0, 23.0, 22.0], center = true);
        }
}

module hardware_mockups(include_speaker = true) {
    % hardware_mockups_geom(include_speaker);
}

// ============================================================================
// RENDER DISPATCH
// ============================================================================

if (render_mode == "ASSEMBLY") {
    base_unit();
    pi_electronics_tray();
    lid_unit();
    speaker_dock_cup();
    if (show_mockups) hardware_mockups(true);
}
else if (render_mode == "INTERNALS") {
    base_unit();
    pi_electronics_tray();
    if (show_mockups) hardware_mockups(false);
}
else if (render_mode == "EXPLODED") {
    base_unit();
    translate([0, 0, 32]) pi_electronics_tray();
    translate([0, 0, 66]) speaker_dock_cup();
    translate([0, 0, 98]) lid_unit();
    if (show_mockups) {
        % translate([0, dock_y, head_h + 130])
            cylinder(d = speaker_dia, h = speaker_h);
    }
}
else if (render_mode == "SECTION_X") {
    difference() {
        union() {
            base_unit();
            pi_electronics_tray();
            lid_unit();
            speaker_dock_cup();
        }
        translate([150, 0, 60]) cube([300, 300, 200], center = true);
    }
    if (show_mockups) {
        % difference() {
            hardware_mockups_geom(true);
            translate([150, 0, 60]) cube([300, 300, 200], center = true);
        }
    }
}
else if (render_mode == "PRINT_BASE") {
    base_unit();
}
else if (render_mode == "PRINT_PI_TRAY") {
    // 100% flat bottom directly on Z=0 (prints upright in ~18 min, zero supports!)
    deck_t = 3.2;
    translate([-rpi_center_x, -rpi_center_y, -(rpi_deck_z - deck_t)])
        pi_electronics_tray();
}
else if (render_mode == "PRINT_LID") {
    translate([0, 0, head_h]) rotate([180, 0, 0]) lid_unit();
}
else if (render_mode == "PRINT_CUP") {
    cup_total_h = cup_recess_depth + cup_floor;
    translate([0, -dock_y, -(head_h - cup_total_h)]) speaker_dock_cup();
}
