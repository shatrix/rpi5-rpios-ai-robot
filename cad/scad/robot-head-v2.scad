// ============================================================================
// SHATROX RPi 5 AI ROBOT - HEAD V2.3 ("LEAN CALISTO MECHA HEAD - FLAT PI + CAM ABOVE")
// ============================================================================
// 4-Part 100% Support-Free Lean Enclosure (+ Fast Split Fit Coupons):
//   1. PRINT_BASE    - Compact two-zone mecha helm base (upright on Z=0):
//                      * 100% body-compatible neck (150x100, 4x M3, 100x20 slot)
//                      * 1.6 mm lean shell with local neck/magnet pads and a
//                        single large hidden open floor with thick (2.8 mm) wide (8 mm)
//                        ribs/side shelves, all fully connected into the base body
//                      * Two-zone front profile:
//                        - Lower visor (z=6..64 mm, 8.5 deg upward tilt) for
//                          3.5" SPI display (side-only floor-grounded rails,
//                          wide-open top insertion path after camera plate off)
//                        - Upper forehead (z=64..92 mm, 0 deg vertical) with a
//                          90 mm wide opening covered by the camera forehead plate
//                      * FLAT HORIZONTAL RPi 5 + NVMe + Armor + GPIO / Motor HAT stack:
//                        NVMe down, fan up, USB-C + micro-HDMI out single wide rear bay,
//                        4x USB-A + Ethernet on +X side bay, PCIe/SD on -X side,
//                        REAR-MOUNTED screwless drop-in 4-corner L-cradle for the
//                        measured 88.2 x 57.6 mm case (0.4 mm clearance, rear wall
//                        0.4 mm from shell inner wall, rear corner shelves + front
//                        pedestals, open top), GPIO/expander/breakout rising forward
//                        clear of the fan; 60.1 mm total stack
//                      * Cheek cutouts for external button pod: 24 x 10 mm wire slot +
//                        2x M3 through-bolt holes on robot-left (-X) cheek
//                      * Wide 45 deg chamfered intake/exhaust slots (fast print)
//   2. PRINT_CAM_PLATE - Front-mounted Camera Module 3 forehead plate (flat face-
//                        down on Z=0, zero supports):
//                        * Covers the 90 mm wide forehead opening with 2x M2.5
//                          screws into internal base bosses; 11.4 x 11.4 mm square
//                          lens/VCM opening, no PCB mounting holes, 0 deg vertical
//                          (camera rotated 180 deg vs Head V1; software rotation 0)
//                        * Removable forward after lid off -> display slides up
//                          along its 8.5-degree tilted rails
//                        * Camera pocket open at rear + bottom side for CSI ribbon
//   3. PRINT_BTN_POD - External screw-on 8 Push Buttons V1.1 cheek pod (flat face-
//                      down on Z=0, zero supports):
//                      * 48 x 40 x 4 mm bezel + rear locating tray for 33.8 x 31.4 mm
//                        PCB; 28.6 x 16.4 mm switch window; open bottom below window
//                        for right-angle header + Dupont plugs/wires
//                      * 2x M3 through-bolts into nuts inside cheek; wire slot below
//                        routes Dupont leads into the head
//   4. PRINT_LID     - Magnetic crown lid with integrated Poly Calisto 3200 dock
//                      (auto-flipped upside-down on Z=0, zero supports):
//                      * Deep tapered tape seat: 7.5 mm depth = full 4.5 mm red
//                        base (98.4 -> 106) + 3 mm silver band (106 -> 108),
//                        socket 99.2 -> 106.8 -> 108.8 (0.4 mm radial tape gap),
//                        7.5 mm side wall for double-sided tape, conical stop rim
//                        98.4 -> 81.4 center opening; all slopes <=45 deg
//                      * Rear-right roof shoulder drop-port (18.5 x 10.5 mm)
//                        outside puck rim for Calisto USB-A plug to +X Pi bay
//                      * Exterior front forehead brow + 45 deg perimeter shear lip
//   5. TEST_CALISTO  - Fit coupon: deep-seat socket ring (prints upside-down)
//   6. TEST_CAM      - Fit coupon: camera plate mounting frame + screw bosses
// ============================================================================

$fn = 72;

/* [Render Mode] */
// ASSEMBLY | EXPLODED | INTERNALS | SECTION_X | PRINT_BASE | PRINT_LID | PRINT_CAM_PLATE | PRINT_BTN_POD | TEST_CALISTO | TEST_CAM
render_mode = "ASSEMBLY";
show_mockups = true;
embedded_magnets = false;

/* [Speakerphone Parameters - Poly / Plantronics Calisto 3200 (Measured)] */
speaker_dia = 108.6;          // Upper body diameter (mm)
speaker_h = 31.1;             // Total height (mm)
speaker_base_dia = 98.4;      // Red rubber base bottom diameter (mm)
speaker_base_h = 4.5;         // Red base height up to silver band start (mm)
speaker_silver_start_dia = 106.0; // Silver band OD at its start (mm)
speaker_silver_3mm_dia = 108.0;   // Silver band OD 3 mm above start (mm)
speaker_silver_insert = 3.0;  // Desired silver-band insertion depth (mm)
dock_seat_depth = speaker_base_h + speaker_silver_insert; // 7.5 mm total seat depth
dock_clear = 0.4;             // Radial tape/clearance allowance (side wall)
dock_socket_depth = 16.0;     // Socket spans full lid height z=92..108
dock_funnel_wall = 2.2;       // Outer socket wall thickness (support-free inverted)
usb_plug_w = 15.0;            // Calipered molded USB-A plug width (mm)
usb_plug_t = 7.3;             // Calipered molded USB-A plug thickness (mm)
usb_port_w = 18.5;            // Roof shoulder drop-port length (15.0 + 3.5 mm)
usb_port_d = 10.5;            // Roof shoulder drop-port width  (7.3 + 3.2 mm)

/* [Outer Hull Dimensions - Lean Two-Zone Camera-Above Profile] */
head_h = 108.0;               // Total height from neck plate z=0 (17 mm shorter than V1!)
split_z = 92.0;               // Magnetic lid seam (lid height = 16.0 mm)
chin_lip_h = 6.0;             // Vertical 0 deg lower chin lip under tilted visor
forehead_z = 64.0;            // Transition from 8.5 deg tilted visor to 0 deg vertical forehead
visor_tilt = 8.5;             // Upward 3.5" display visor tilt (degrees)
wall = 1.6;                   // Lean 4-perimeter FDM wall (matches robot-body-mecha)

// Compact octagon footprint (covers 150x100 neck, clears body-lid M3 bosses +/-81,+/-63.5)
w_bot = 172.0;
w_chin = 174.0;               // At z = chin_lip_h (6 mm)
w_mid = 176.0;                // Subtle cheek swell at z = 30 mm
w_forehead = 172.0;           // At z = forehead_z (64 mm)
w_split = 168.0;              // At z = split_z (92 mm)
w_top = 160.0;                // At z = head_h (108 mm)

y_front_bot = 66.0;           // +Y = Front (vertical z=0..6 mm)
y_rear_bot = -66.0;           // -Y = Rear
y_rear_top = -66.0;

bevel_bot = 28.0;             // Corner diag 124 mm: covers neck (119.1) & clears bosses (136.4)
bevel_chin = 24.0;
bevel_mid = 20.0;
bevel_forehead = 18.0;
bevel_split = 16.0;
bevel_top = 14.0;

// Derived front Y along lower tilted visor & vertical forehead
y_front_forehead = y_front_bot - (forehead_z - chin_lip_h) * tan(visor_tilt);  // +57.33 mm
y_front_split = y_front_forehead;                                              // Vertical 0 deg!
y_front_top = y_front_forehead;                                                // Vertical 0 deg!

// Top crown center Y for the Calisto 3200 funnel dock (123.3 mm deep -> 6.7 mm front/rear rim!)
top_d = y_front_top - y_rear_top;
dock_y = (y_front_top + y_rear_top) / 2;   // -4.33 mm

// Roof shoulder USB-A drop-port center (rear-right +X, directly over flat Pi 5
// USB-A bay, strictly outside the 110 mm funnel rim!)
usb_port_x = 53.5;
usb_port_y = -41.5;

/* [Body Neck Interface - Locked to robot-body-mecha.scad] */
neck_plate_w = 150.0;
neck_plate_d = 100.0;
neck_slot_w = 100.0;
neck_slot_d = 20.0;
neck_screw_dia = 3.4;         // M3 clearance
neck_pad_dia = 11.5;
neck_pad_h = 3.2;

/* [Magnetic Lid & Shear Interlock Lip] */
mag_diam = 6.5;
mag_height = 2.2;
mag_cover_thick = 0.6;
lip_h = 3.2;
lip_thick = 1.4;
lip_tol = 0.35;

/* [3.5" SPI Display - MHS-3.5inch (Lower Tilted Visor, Side-Rail Drop-In)] */
disp_pcb_w = 85.5;
disp_pcb_h = 55.6;
disp_pcb_thick = 7.0;
disp_win_w = 75.0;
disp_win_h = 50.0;
disp_center_z = 35.0;         // PCB z=7.5..62.5 mm, active window z=10.3..59.7 mm

/* [Camera Module 3 Front-Mounted Forehead Plate] */
cam_pcb_w = 25.4;
cam_pcb_h = 25.4;
cam_pcb_thick = 2.2;
cam_depth = 12.5;
cam_square_w = 11.0;          // Square lens/VCM housing measured on module
cam_square_clear = 0.4;       // 0.2 mm/side print clearance -> 11.4 x 11.4 opening
cam_square_opening = cam_square_w + cam_square_clear;
cam_lens_z_offset = -2.47;    // Shift opening down/away from top wall (lens-side orientation used in head)
cam_z = 78.0;                 // 0 deg vertical (camera rotated 180 vs Head V1 -> software rotation 0)
cam_bay_w = 90.0;             // Clear forehead opening for 85.5 mm display PCB slide
cam_plate_w = 104.0;          // Front plate overlap (7 mm each side of opening)
cam_plate_h = split_z - forehead_z - 0.2; // 27.8 mm (top at z=91.8)
cam_plate_t = 2.0;
cam_plate_z_bot = forehead_z; // 64.0 mm
cam_plate_z_top = split_z - 0.2; // 91.8 mm
cam_plate_offset = 0.1;       // 0.1 mm assembly clearance behind plate (no coplanar clash)
cam_plate_front_y = y_front_forehead + cam_plate_offset + cam_plate_t; // 59.43 mm
cam_screw_dx = 49.0;          // 2x M2.5 plate screws into base bosses at x=+/-49.0
cam_screw_clear_d = 2.8;      // M2.5 clearance through plate & wall
cam_pilot_d = 2.0;            // M2.5 self-tap pilot in base bosses
cam_boss_d = 7.0;
cam_boss_len = 6.0;           // Internal mounting boss behind front wall
cam_boss_min_x = cam_screw_dx - cam_boss_d / 2; // 45.5 mm > 45.0 mm clear opening!
cam_gusset_w = 7.0;           // 45-deg support-free gusset under each boss
cam_front_stop_d = 6.2;       // Plate front face to Camera PCB front face
cam_pocket_depth = 10.8;      // Plate front face to rear of camera housing
cam_pocket_inner = cam_pcb_w + 0.4;  // 25.8 mm PCB pocket
cam_pocket_wall = 0.9;        // 27.6 mm outer housing (fits 28 mm opening)
cam_pocket_outer = cam_pocket_inner + 2 * cam_pocket_wall;

/* [8 Push Buttons V1.1 PCB - External Screw-On Cheek Pod] */
btn_side = -1;                // -1 = robot's left cheek (viewer's right, same as V1)
btn_pcb_w = 33.8;             // Calipered width along Y (mm)
btn_pcb_h = 31.4;             // Calipered height along Z (mm)
btn_pcb_thick = 1.6;          // Standard FR4 PCB thickness (mm)
btn_slot_tol = 0.5;           // PCB pocket clearance (total)
btn_win_w = 28.6;             // Exposes all 4x2 tactile switches cleanly
btn_win_h = 16.4;             // Matches asymmetric 2-row switch zone
btn_win_z_off = 2.4;          // Switch array sits +2.4 mm above PCB geometric center
btn_center_y = 14.0;          // Forward thumb reach, clear of rear USB-A bay & front magnet
btn_center_z = 66.0;          // Forward cheek mounting center
// External pod (local frame: x=0 outer cheek surface, -x outward, +x inward)
btn_pod_w = 48.0;             // Bezel width along Y
btn_pod_h = 40.0;             // Bezel height along Z
btn_plate_t = 2.4;            // Front bezel thickness
btn_pcb_back_gap = 0.2;       // Gap from PCB back to cheek outer surface
btn_pcb_x_back = -btn_pcb_back_gap;             // -0.2
btn_pcb_x_front = btn_pcb_x_back - btn_pcb_thick; // -1.8
btn_plate_x_in = btn_pcb_x_front;               // -1.8
btn_plate_x_out = btn_plate_x_in - btn_plate_t; // -4.2
btn_tray_depth = 1.6;         // Rear locating tray wall depth (from plate back toward shell)
btn_tray_wall = 2.2;          // Tray perimeter wall thickness
btn_tray_inner_w = btn_pcb_w + btn_slot_tol;    // 34.3
btn_tray_inner_h = btn_pcb_h + 0.4;             // 31.8
btn_screw_y = 20.5;           // 2x M3 through-bolt positions (local +/-Y)
btn_screw_d = 3.4;            // M3 clearance
btn_wire_slot_z = -26.0;      // Cheek wire pass-through center (local Z)
btn_wire_slot_w = 24.0;
btn_wire_slot_h = 10.0;

/* [Pi 5 + NVMe + Armor + GPIO Stack - FLAT HORIZONTAL] */
// Flat orientation: NVMe bottom, Pi middle, Armor/fan top; GPIO/expander/HAT rises up.
//   - Rear (-Y):  USB-C power + 2x micro-HDMI through rear wall port windows
//   - Front (+Y): 40-pin GPIO header; 90-deg expander / Motor HAT / breakout up
//   - Right (+X): 4x USB-A + Gigabit Ethernet (open side bay / Calisto USB)
//   - Left (-X):  PCIe NVMe FFC + microSD + Wi-Fi antenna
rpi_len = 88.2;               // Along X (measured Pi 5 + case length)
rpi_wid = 57.6;               // Along Y (measured Pi 5 + case depth)
rpi_thick = 30.0;             // Along Z (NVMe + Pi 5 + Armor heatsink/fan)
rpi_stack_total = 60.1;       // Calipered total height incl. GPIO expander/breakout plug
rpi_center_x = 0.0;           // Spans x=-44.1..+44.1 -> clears all 4 neck M3 screws (+/-65)
rpi_bottom_z = 10.0;          // NVMe/case bottom height above floor (corner shelf top)
rpi_center_y = -32.8;         // Rear cradle wall y=-64.0 (0.4 mm off shell inner wall)
rpi_top_z = rpi_bottom_z + rpi_thick;                    // 40.0 mm
rpi_stack_top_z = rpi_bottom_z + rpi_stack_total;        // 70.1 mm
rpi_exp_h = rpi_stack_total - rpi_thick;                 // 30.1 mm above Armor top
// Rigid 90-deg GPIO expander + blue breakout stack footprint (rotated from caliper).
// Placed FORWARD of the GPIO front edge, away from the fan/CPU, into the open bay:
exp_w = 62.0;
exp_d = 38.0;
exp_center_x = rpi_center_x - 8.0;                     // spans x=-39..+23 mm
exp_rear_y = rpi_center_y + rpi_wid / 2 - 8.0;         // 8 mm overlap on Pi front edge, clear of fan
exp_center_y = exp_rear_y + exp_d / 2.0;               // spans y=-11.2..+26.8 mm
exp_bottom_z = rpi_top_z;
exp_top_z = rpi_stack_top_z;
exp_h = exp_top_z - exp_bottom_z;

/* [Pi 5 + Case Screwless Drop-In Corner Cradle] */
pi_clear = 0.4;               // Snug clearance around 88.2 x 57.6 mm Pi/case per side
pi_cradle_wall = 4.0;         // Thicker outer corner walls (grow OUTSIDE; inside unchanged)
pi_rear_wall_t = 2.5;         // Rear wall limited by shell: 2.4 mm + 0.1 mm fused into shell wall
pi_cradle_block = 14.0;       // Corner shelf block = wall + clearance + 9.6 mm under case
pi_cradle_h = 26.0;           // Total wall height from floor (16 mm tall above case seat)
pi_arm_front = 2.0;           // Front corner arm length along X (printable front support slope)
pi_arm_rear = 4.0;            // Rear corner arm length along X (clear of rear port bay)
pi_arm_side = 3.5;            // Side corner arm length along Y (clear of neck slot + side ports)
// Two front support pedestals behind the neck slot (top at z = 10 mm case seat)
pi_ped_x = 36.5;
pi_ped_y = -14.3;
pi_ped_w = 14.0;
pi_ped_d = 7.4;

/* [Floor Save Cutout - Single Hidden Open Area on Top of Body Lid] */
// Keep perimeter ring + front strip + pads/rails tied by thickened one-ended tabs.
floor_ring_w = 10.0;          // Continuous perimeter floor flange (widened for structure)
floor_front_keep = 15.0;      // Front floor strip for display rail feet (y > 51 mm)
floor_rib_w = 8.0;            // Wider reinforced floor ribs/tabs/rails
floor_h = 2.8;                // Thickened floor rib height (base sheet remains 1.6)
neck_keep_r = 9.0;            // Floor keep radius around 4x neck M3 pads (+/-65,+/-40)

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

// Fast-printing vertical slot with 45 deg top & bottom pointed caps (zero overhang!)
module chamfered_slot_2d(w, h) {
    hw = w / 2;
    body_hh = max(0.5, h / 2 - hw);
    polygon([
        [  0,  body_hh + hw],
        [ hw,  body_hh],
        [ hw, -body_hh],
        [  0, -body_hh - hw],
        [-hw, -body_hh],
        [-hw,  body_hh]
    ]);
}

function visor_y_at(z) =
    (z <= chin_lip_h) ? y_front_bot
    : (z <= forehead_z) ? y_front_bot - (z - chin_lip_h) * tan(visor_tilt)
    : y_front_forehead;

// Two-zone mecha hull:
//   z = 0..6 mm:     vertical chin lip
//   z = 6..64 mm:    8.5 deg upward-tilted lower visor (subtle cheek swell at z=30)
//   z = 64..108 mm:  0 deg vertical forehead (Camera Module 3 level & deep crown!)
module head_hull_outer(inset = 0) {
    z_mid = 30.0;
    y_mid = visor_y_at(z_mid);
    union() {
        // Zone 1: vertical chin lip (z = 0..6)
        hull() {
            translate([0, 0, inset])
                linear_extrude(0.2)
                oct_profile_2d(w_bot - 2 * inset, y_rear_bot + inset, y_front_bot - inset,
                               max(bevel_bot - inset, 4), max(bevel_bot - inset, 4));
            translate([0, 0, chin_lip_h - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(w_chin - 2 * inset, y_rear_bot + inset, y_front_bot - inset,
                               max(bevel_chin - inset, 4), max(bevel_chin - inset, 4));
        }
        // Zone 2a: lower visor cheek swell (z = 6..30)
        hull() {
            translate([0, 0, chin_lip_h - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(w_chin - 2 * inset, y_rear_bot + inset, y_front_bot - inset,
                               max(bevel_chin - inset, 4), max(bevel_chin - inset, 4));
            translate([0, 0, z_mid - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(w_mid - 2 * inset, y_rear_bot + inset, y_mid - inset,
                               max(bevel_mid - inset, 4), max(bevel_mid - inset, 4));
        }
        // Zone 2b: upper visor taper (z = 30..64)
        hull() {
            translate([0, 0, z_mid - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(w_mid - 2 * inset, y_rear_bot + inset, y_mid - inset,
                               max(bevel_mid - inset, 4), max(bevel_mid - inset, 4));
            translate([0, 0, forehead_z - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(w_forehead - 2 * inset, y_rear_bot + inset, y_front_forehead - inset,
                               max(bevel_forehead - inset, 4), max(bevel_forehead - inset, 4));
        }
        // Zone 3: vertical 0 deg forehead & crown (z = 64..108)
        hull() {
            translate([0, 0, forehead_z - 0.1])
                linear_extrude(0.4)
                oct_profile_2d(w_forehead - 2 * inset, y_rear_bot + inset, y_front_forehead - inset,
                               max(bevel_forehead - inset, 4), max(bevel_forehead - inset, 4));
            translate([0, 0, split_z])
                linear_extrude(0.2)
                oct_profile_2d(w_split - 2 * inset, y_rear_bot + inset, y_front_split - inset,
                               max(bevel_split - inset, 4), max(bevel_split - inset, 4));
            translate([0, 0, head_h - inset - 0.2])
                linear_extrude(0.2)
                oct_profile_2d(w_top - 2 * inset, y_rear_top + inset, y_front_top - inset,
                               max(bevel_top - inset, 4), max(bevel_top - inset, 4));
        }
    }
}

function cheek_x_at(z) =
    (z <= 30.0)
    ? (w_chin / 2) + ((w_mid - w_chin) / 2) * max(0, (z - chin_lip_h) / (30.0 - chin_lip_h))
    : (z <= forehead_z)
    ? (w_mid / 2) + ((w_forehead - w_mid) / 2) * ((z - 30.0) / (forehead_z - 30.0))
    : (z <= split_z)
    ? (w_forehead / 2) + ((w_split - w_forehead) / 2) * ((z - forehead_z) / (split_z - forehead_z))
    : (w_split / 2) + ((w_top - w_split) / 2) * ((z - split_z) / (head_h - split_z));

function cheek_tilt_deg() = atan(((w_forehead - w_split) / 2) / (split_z - forehead_z));

// ============================================================================
// BODY NECK INTERFACE (EXACT MATCH TO robot-body-mecha.scad)
// ============================================================================

module neck_mount_holes() {
    drill_h = 30;
    // Central 100 x 20 mm cable slot: cut through the floor slab only
    // (z = -0.5..1.9 mm), preserving the exact body-neck slot while allowing
    // rear-mounted Pi corner supports above the floor.
    slot_cut_h = 2.4;
    translate([0, 0, 0.7])
    hull() {
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * (neck_slot_w / 2 - 10), sy * (neck_slot_d / 2 - 10), 0])
                cylinder(r = 10, h = slot_cut_h, center = true);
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
// MAGNET CORNERS, INTERLOCK LIP & FRONT CAMERA-POD KEEPER LEDGE
// ============================================================================

mag_corners = [
    [-67,  41],
    [ 67,  41],
    [-68, -53],
    [ 68, -53]
];

module corner_magnet_brackets_base() {
    for (pt = mag_corners) {
        sx = sign(pt[0]);
        sy = sign(pt[1]);
        hull() {
            translate([pt[0], pt[1], split_z - 1.2])
                cylinder(r = 7.0, h = 2.4, center = true);
            translate([sx * (w_split / 2 - wall + 0.5), pt[1], split_z - 18])
                cube([2, 7, 0.2], center = true);
            translate([pt[0], (sy > 0 ? y_front_split - wall + 0.8 : y_rear_bot + wall), split_z - 18])
                cube([7, 2, 0.2], center = true);
            translate([sx * (w_split / 2 - wall - 0.8), (sy > 0 ? y_front_split - wall + 1.5 : y_rear_bot + wall + 0.8), split_z - 28])
                sphere(r = 1.8);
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
            cylinder(r = 7.0, h = post_h, center = true);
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
    lip_inset = wall + lip_tol;
    lip_inner = lip_inset + lip_thick;
    difference() {
        union() {
            translate([0, 0, split_z - lip_h])
                linear_extrude(lip_h + 0.6)
                oct_profile_2d(
                    w_split - 2 * lip_inset,
                    y_rear_bot + lip_inset,
                    y_front_split - lip_inset,
                    bevel_split - lip_inset,
                    bevel_split - lip_inset
                );
            hull() {
                translate([0, 0, split_z + 0.2])
                    linear_extrude(0.4)
                    oct_profile_2d(
                        w_split - 2 * (wall - 0.4),
                        y_rear_bot + (wall - 0.4),
                        y_front_split - (wall - 0.4),
                        bevel_split - (wall - 0.4),
                        bevel_split - (wall - 0.4)
                    );
                translate([0, 0, split_z + 2.8])
                    linear_extrude(0.4)
                    oct_profile_2d(
                        w_split - 2 * (wall - 0.4),
                        y_rear_bot + (wall - 0.4),
                        y_front_split - (wall - 0.4),
                        bevel_split - (wall - 0.4),
                        bevel_split - (wall - 0.4)
                    );
            }
        }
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
                translate([0, 0, split_z + 3.0])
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
                cylinder(r = 9.0, h = lip_h * 2 + 10, center = true);
        }
        // Clear front camera plate / opening zone
        translate([0, y_front_split - 6.0, split_z])
            cube([cam_plate_w + 4.0, 20.0, lip_h * 2 + 10], center = true);
    }
}

// Subtle exterior forehead crown brow on PRINT_LID (zero overhang upside-down).
// The camera plate is screw-mounted to PRINT_BASE, so no internal lid keeper is needed.
module lid_front_brow() {
    difference() {
        hull() {
            translate([0, y_front_split + 3.2, split_z + 1.4])
                cube([cam_plate_w + 10.0, 1.4, 2.6], center = true);
            translate([0, y_front_split - 1.2, split_z + 1.4])
                cube([cam_plate_w + 18.0, 1.4, 2.8], center = true);
            translate([0, y_front_top - 0.3, head_h - 0.4])
                cube([cam_plate_w + 6.0, 1.4, 0.8], center = true);
        }
        head_hull_outer(wall);
        translate([0, 0, head_h + 25]) cube([300, 300, 50], center = true);
        translate([0, 0, split_z - 25]) cube([300, 300, 50], center = true);
    }
}

// ============================================================================
// LOWER TILTED VISOR: 3.5" DISPLAY SIDE RAILS (TOP INSERTION PATH WIDE OPEN)
// ============================================================================
// Floor-grounded 8.5 deg tilted side channels for the 3.5" display. Above
// z=64 the forehead opening is 90 mm wide with NO rails/shoulders, so the
// 85.5 mm PCB drops straight in from the top once the camera plate is removed.

module display_rails_tilted() {
    // 1. Lower 8.5 deg tilted display rails (grounded straight to z = 1.6 mm floor!)
    rail_depth = 11.5;
    rail_w = 7.5;
    slot_w = 4.2;
    x_rail = (disp_pcb_w + 1.0) / 2 + (rail_w / 2 - slot_w);   // ~44.9 mm
    rail_len = (forehead_z - chin_lip_h) / cos(visor_tilt) + 1.0;
    slot_bot_local = -(disp_pcb_h / 2 + 0.4);

    intersection() {
        translate([0, visor_y_at(disp_center_z), disp_center_z])
        rotate([visor_tilt, 0, 0]) {
            for (sx = [-1, 1]) {
                translate([sx * x_rail, -wall - rail_depth / 2 + 0.4, 0])
                difference() {
                    // Extends solidly down to floor (clipped cleanly at z=0 & z=forehead_z)
                    translate([0, 0, -2.5])
                        cube([rail_w, rail_depth, rail_len + 10.0], center = true);
                    // Display PCB drop-in slot (stops at slot_bot_local -> built-in rest!)
                    slot_h = (rail_len / 2 - slot_bot_local) + 14.0;
                    translate([-sx * (rail_w / 2 - slot_w / 2 + 0.2),
                               rail_depth / 2 - (disp_pcb_thick + 1.0) / 2 - 0.8,
                               slot_bot_local + slot_h / 2])
                        cube([slot_w + 0.4, disp_pcb_thick + 1.0, slot_h], center = true);
                }
            }
        }
        // Clip cleanly inside lower visor zone (z = 1.0..forehead_z + 0.2)
        intersection() {
            head_hull_outer(0.4);
            translate([0, 0, forehead_z / 2]) cube([300, 300, forehead_z + 0.4], center = true);
        }
    }
}

// Front forehead opening (90 mm wide x z=64..92) for camera release + display top insertion
module forehead_opening_cutout() {
    translate([0, y_front_forehead - 2.0, (forehead_z + split_z) / 2])
        cube([cam_bay_w, 16.0, (split_z - forehead_z) + 2.0], center = true);
}

module visor_bezel_frame_base() {
    // Slim 2.2 mm sculpted exterior bezel framing the lower 8.5 deg visor (<=40 deg bottom ramp)
    mask_w_outer = disp_win_w + 24.0;
    mask_w_inner = disp_win_w + 16.0;
    mask_z_bot = chin_lip_h + 1.0;
    mask_z_top = forehead_z;
    mask_h = mask_z_top - mask_z_bot;
    mask_zc = (mask_z_bot + mask_z_top) / 2;

    difference() {
        translate([0, visor_y_at(mask_zc), mask_zc])
        rotate([visor_tilt, 0, 0])
        hull() {
            translate([0, 2.0, 1.0])
                cube([mask_w_inner, 1.0, mask_h - 6.0], center = true);
            translate([0, -1.6, 0])
                cube([mask_w_outer, 1.6, mask_h], center = true);
        }
        head_hull_outer(wall);
        translate([0, 0, forehead_z + 50]) cube([300, 300, 100], center = true);
    }
}

module front_display_and_forehead_cutout() {
    // 1. Lower tilted 3.5" display window (open upward into forehead bay -> ZERO bridge!)
    translate([0, visor_y_at(disp_center_z), disp_center_z])
    rotate([visor_tilt, 0, 0]) {
        translate([0, 0.5, 4.0])
            cube([disp_win_w, 10.0, disp_win_h + 8.0], center = true);
        hull() {
            translate([0, 1.4, 4.0]) cube([disp_win_w + 3.4, 1.0, disp_win_h + 10.0], center = true);
            translate([0, -1.2, 4.0]) cube([disp_win_w, 1.0, disp_win_h + 8.0], center = true);
        }
    }
    // 2. Wide-open forehead bay: 90 x 28 mm for display top insertion + camera housing
    forehead_opening_cutout();
}

// ============================================================================
// PART 3: FRONT-MOUNTED CAMERA MODULE 3 FOREHEAD PLATE (PRINT_CAM_PLATE)
// ============================================================================
// Prints 100% FLAT FACE-DOWN on Z=0 (0.00 mm^2 overhang, textured outer finish!):
//   - 104 x 27.8 x 2.0 mm exterior plate covers the 90 x 28 mm forehead opening
//     and sits 2 mm proud of the forehead face (screws from front, 2x M2.5)
//   - Rear camera housing (27.6 x 27.6 x 8.8 mm) passes through the 90 x 28 mm
//     opening, with 0.2/0.3 mm clearance; 100% open rear for straight CSI exit
//   - Camera PCB sits behind the front stop: 25.8 mm square pocket, no PCB
//     mounting holes (pocket retention), 11.4 mm square lens/VCM opening
//   - Bottom side of the camera pocket is open for the CSI ribbon connector/cable
//   - Service: remove lid -> remove 2 screws -> pull plate straight forward ->
//     slide 3.5" display straight up through the now-unobstructed 90 mm opening

module camera_forehead_plate() {
    plate_zc = (cam_plate_z_bot + cam_plate_z_top) / 2;
    y_pf = cam_plate_front_y;                 // outer face (front, +Y)
    y_pb = y_front_forehead + cam_plate_offset; // plate back (0.1 mm off forehead wall)
    housing_rear_y = y_pf - cam_pocket_depth; // 48.63 mm
    pcb_front_y = y_pf - cam_front_stop_d;    // 53.23 mm (front stop inner face)
    pcb_center_y = pcb_front_y - cam_pcb_thick / 2;
    housing_len = y_pb - housing_rear_y;      // 8.8 mm behind plate

    color("#F5A623")
    difference() {
        union() {
            // 1. Exterior forehead plate (covers 90 mm opening with 7 mm overlap/side)
            translate([0, y_pb + cam_plate_t / 2, plate_zc])
                cube([cam_plate_w, cam_plate_t, cam_plate_h], center = true);

            // 2. Camera rear housing box passing through the forehead opening
            translate([0, housing_rear_y + housing_len / 2, cam_z])
                cube([cam_pocket_outer, housing_len + 0.2, cam_pocket_outer], center = true);

            // 3. 2x M2.5 front plate mounting ears integrated into the 2 mm plate
            // (already part of the 104 mm plate; screws pass into base bosses)
        }

        // Camera PCB pocket, open at the rear (-Y) for the CSI ribbon
        translate([0, housing_rear_y - 1.0 + (pcb_front_y - (housing_rear_y - 1.0)) / 2, cam_z])
            cube([cam_pocket_inner, (pcb_front_y - housing_rear_y) + 1.0, cam_pocket_inner], center = true);

        // Square lens/VCM opening through front stop + plate (11.4 x 11.4 for 11 x 11 housing)
        // Shifted -2.47 mm in Z (away from top wall) for the module orientation in the head.
        translate([0, y_pf - cam_front_stop_d / 2, cam_z + cam_lens_z_offset])
            cube([cam_square_opening, cam_front_stop_d + 2.0, cam_square_opening], center = true);

        // Open bottom side of the camera pocket for the CSI connector/ribbon
        // (removes only the bottom wall between the side walls; plate + front stop stay intact)
        translate([0, (housing_rear_y - 1.0 + pcb_front_y) / 2, 64.65])
            cube([cam_pocket_inner, (pcb_front_y - (housing_rear_y - 1.0)) + 0.2, 1.5], center = true);

        // 2x M2.5 clearance holes through the exterior plate
        for (sx = [-1, 1]) {
            translate([sx * cam_screw_dx, y_pb + cam_plate_t / 2, cam_z])
                rotate([90, 0, 0])
                cylinder(d = cam_screw_clear_d, h = cam_plate_t + 2.0, center = true, $fn = 24);
        }
    }
}

// ============================================================================
// 8 PUSH BUTTONS V1.1: SCREWLESS INTERNAL SLIDE-IN POCKET (ZERO EXPOSED WIRES)
// ============================================================================

module btn_local_frame() {
    // Local frame: x=0 at outer cheek surface (center), -x outward, +x inward.
    // Corrected tilt sign so the frame is flush with the tapered cheek.
    translate([btn_side * cheek_x_at(btn_center_z), btn_center_y, btn_center_z])
    rotate([0, -btn_side * cheek_tilt_deg(), 0])
        children();
}

module button_pod_local() {
    // External screw-on button bezel + rear locating tray.
    // Prints face-down (outer bezel face on Z=0, tray walls grow +Z).
    plate_xc = (btn_plate_x_in + btn_plate_x_out) / 2;
    tray_x_front = btn_plate_x_in;
    tray_x_rear = btn_plate_x_in + btn_tray_depth;
    tray_xc = (tray_x_front + tray_x_rear) / 2;
    tray_outer_w = btn_tray_inner_w + 2 * btn_tray_wall;
    tray_outer_h = btn_tray_inner_h + 2 * btn_tray_wall;
    win_z_bottom = btn_win_z_off - btn_win_h / 2;  // -5.8

    color("#F5A623")
    difference() {
        union() {
            // 1. Front bezel plate (48 x 40 x 2.4)
            translate([plate_xc, 0, 0])
                cube([btn_plate_t, btn_pod_w, btn_pod_h], center = true);

            // 2. Rear locating tray walls around PCB (open back toward shell)
            translate([tray_xc, 0, 0])
                cube([btn_tray_depth, tray_outer_w, tray_outer_h], center = true);
        }

        // PCB pocket, open toward rear/shell
        translate([tray_xc + 0.1, 0, 0])
            cube([btn_tray_depth + 0.4, btn_tray_inner_w, btn_tray_inner_h], center = true);

        // Switch window through front bezel
        translate([plate_xc, 0, btn_win_z_off])
            cube([btn_plate_t + 1.0, btn_win_w, btn_win_h], center = true);

        // Open bottom of bezel below the switch window for right-angle header/Duponts
        translate([plate_xc - 0.1, 0, (win_z_bottom - btn_pod_h / 2) / 2])
            cube([btn_plate_t + 0.2, btn_tray_inner_w, (win_z_bottom + btn_pod_h / 2) + 0.4], center = true);

        // 2x M3 through-bolt clearance holes (local Y = +/-20.5, Z = 0)
        for (sy = [-1, 1])
            translate([plate_xc, sy * btn_screw_y, 0])
                rotate([0, 90, 0])
                cylinder(d = btn_screw_d, h = btn_plate_t + 2.0, center = true, $fn = 24);
    }
}

module button_pod_assembly() {
    btn_local_frame() button_pod_local();
}

module button_pod_mount_cutouts() {
    btn_local_frame() {
        // Cheek wire pass-through slot below the pod
        translate([0.8, 0, btn_wire_slot_z])
            cube([4.0, btn_wire_slot_w, btn_wire_slot_h], center = true);
        // 2x M3 through-bolt holes through cheek
        for (sy = [-1, 1])
            translate([0.8, sy * btn_screw_y, 0])
                rotate([0, 90, 0])
                cylinder(d = btn_screw_d, h = 4.0, center = true, $fn = 24);
    }
}

// ============================================================================
// CAMERA PLATE MOUNTING BOSSES (SUPPORT-FREE 45-DEG GUSSETS UNDER BOSSES)
// ============================================================================

module y_cylinder(d, y0, y1, x, z) {
    // Cylinder along +Y from y0 to y1 (y1 > y0)
    translate([x, y0, z])
        rotate([-90, 0, 0])
        cylinder(d = d, h = y1 - y0, $fn = 32);
}

module cam_plate_bosses_base() {
    y_inner = y_front_forehead - wall;  // 55.73 mm
    for (sx = [-1, 1]) {
        x = sx * cam_screw_dx;
        // Horizontal M2.5 self-tap boss behind the front wall (0.2 mm embedded)
        translate([x, y_inner - cam_boss_len / 2 + 0.1, cam_z])
            rotate([90, 0, 0])
            cylinder(d = cam_boss_d, h = cam_boss_len + 0.2, center = true, $fn = 32);
        // 45-deg printable gusset underneath the boss (zero supports upright):
        // underside slopes from wall z=67.0 up to boss bottom z~74.5 over ~5.3 mm Y.
        hull() {
            translate([x, y_inner - 0.2, 72.75])
                cube([cam_gusset_w, 1.2, 11.5], center = true);
            translate([x, y_inner - cam_boss_len + 0.5, 74.1])
                cube([cam_gusset_w, 1.0, 1.4], center = true);
        }
    }
}

module cam_plate_mount_holes_base() {
    for (sx = [-1, 1]) {
        x = sx * cam_screw_dx;
        // M2.5 clearance through the 1.6 mm front wall
        y_cylinder(cam_screw_clear_d, 55.4, 62.0, x, cam_z);
        // Blind M2.5 self-tap pilot into the boss (leaves 0.67 mm cap at tip)
        y_cylinder(cam_pilot_d, 50.4, 56.2, x, cam_z);
    }
}

// ============================================================================
// FLAT HORIZONTAL RPi 5 + NVMe + ARMOR CRADLE (ZERO TRAY!)
// ============================================================================

module flat_pi_cradle() {
    // Screwless drop-in cradle: 4 corner L-walls locate the measured 88.2 x 57.6 mm
    // Pi + case with 0.4 mm clearance, open top. Rear corner blocks carry 12 x 12 mm
    // shelves under the case; front walls are carried by sloped wedges from the side
    // floor shelves; two front pedestals support the case bottom at z = 10.
    outer_x = rpi_len / 2 + pi_clear + pi_cradle_wall;      // 48.5 mm (inside unchanged)
    inner_x = rpi_len / 2 + pi_clear;                       // 44.5 mm
    outer_y_front = rpi_center_y + rpi_wid / 2 + pi_clear + pi_cradle_wall; // +0.4
    outer_y_rear = rpi_center_y - rpi_wid / 2 - pi_clear - pi_rear_wall_t;  // -64.5 (fused to shell)
    inner_y_front = rpi_center_y + rpi_wid / 2 + pi_clear;  // -3.6
    inner_y_rear = rpi_center_y - rpi_wid / 2 - pi_clear;   // -62.0
    wall_h = pi_cradle_h - rpi_bottom_z;                    // 16.0 mm above shelf

    for (sx = [-1, 1], sy = [-1, 1]) {
        outer_y = sy > 0 ? outer_y_front : outer_y_rear;
        inner_y = sy > 0 ? inner_y_front : inner_y_rear;
        arm_edge = sy > 0 ? pi_arm_front : pi_arm_rear;

        // Rear corners: solid 12 x 12 shelf block (z = 0..10) under case corner.
        // Front corners: L-wall rises directly from the floor (clear of neck slot).
        if (sy < 0) {
            x_shelf_edge = outer_x - pi_cradle_block;
            y_shelf_edge = outer_y - sy * pi_cradle_block;
            xc = sx * (outer_x - pi_cradle_block / 2);
            yc = (outer_y + y_shelf_edge) / 2;
            translate([xc, yc, rpi_bottom_z / 2])
                cube([pi_cradle_block, pi_cradle_block, rpi_bottom_z], center = true);
        }

        wall_z0 = rpi_bottom_z;
        wall_h_actual = pi_cradle_h - wall_z0;

        // Wall B: runs along front/rear edge (normal Y)
        x_wall_inner = inner_x - arm_edge;
        xb_min = min(sx * outer_x, sx * x_wall_inner);
        xb_max = max(sx * outer_x, sx * x_wall_inner);
        yb_min = min(outer_y, inner_y);
        yb_max = max(outer_y, inner_y);
        translate([(xb_min + xb_max) / 2, (yb_min + yb_max) / 2,
                   wall_z0 + wall_h_actual / 2])
            cube([xb_max - xb_min, yb_max - yb_min, wall_h_actual], center = true);

        // Wall A: runs along side edge (normal X)
        xa_min = min(sx * inner_x, sx * outer_x);
        xa_max = max(sx * inner_x, sx * outer_x);
        y_wall_end = inner_y - sy * pi_arm_side;
        ya_min = min(outer_y, y_wall_end);
        ya_max = max(outer_y, y_wall_end);
        translate([(xa_min + xa_max) / 2, (ya_min + ya_max) / 2,
                   wall_z0 + wall_h_actual / 2])
            cube([xa_max - xa_min, ya_max - ya_min, wall_h_actual], center = true);

        // Front corners: sloped support wedge from the thickened side floor
        // rail (x = 50.5..58.5) up to the front corner shelf/walls at z = 10.
        // Outer skirt slope is < 45 deg from vertical (support-free upright).
        if (sy > 0) {
            hull() {
                translate([sx * 54.5, -3.0, 1.65])
                    cube([floor_rib_w, 7.0, 0.1], center = true);
                translate([(xb_min + xb_max) / 2, (ya_min + ya_max) / 2, 9.95])
                    cube([xb_max - xb_min, ya_max - ya_min, 0.1], center = true);
            }
        }
    }

    // Front support pedestals behind the neck slot (top z = 10.0 case seat)
    for (sx = [-1, 1])
        translate([sx * pi_ped_x, pi_ped_y, rpi_bottom_z / 2])
            cube([pi_ped_w, pi_ped_d, rpi_bottom_z], center = true);
}

// ============================================================================
// OPEN FLOOR: PERIMETER RING + PADS + RIBS (HIDDEN CUTOUTS ON BODY LID)
// ============================================================================

module floor_keep_solids(h) {
    y_front_rib_end = y_front_bot - floor_front_keep;  // 51.0 mm
    // Each kept floor shape is a separate CSG solid so OpenSCAD 2021 difference()
    // performs a true union subtraction (no overlapping raw meshes).
    // Front floor strip (display rail feet)
    linear_extrude(h)
        translate([0, (y_front_rib_end + 80.0) / 2])
        square([220.0, 80.0 - y_front_rib_end], center = true);
    // SINGLE LARGE OPEN FLOOR AREA: only short one-ended peninsulas keep the
    // pads tied to the nearest perimeter (no full-span dividing ribs/cells).
    // Neck pads: front pair tied to front strip; rear pair tied to rear ring.
    for (sx = [-1, 1]) {
        linear_extrude(h)
            translate([sx * 65.0, (40.0 + y_front_rib_end) / 2])
            square([floor_rib_w, (y_front_rib_end - 40.0) + 4.0], center = true);
        linear_extrude(h)
            translate([sx * 65.0, -50.0])
            square([floor_rib_w, 21.0], center = true);
    }
    // Pi corner-cradle floor pads + one-ended thickened rails to the side ring.
    outer_x = rpi_len / 2 + pi_clear + pi_cradle_wall;
    outer_y_rear = rpi_center_y - rpi_wid / 2 - pi_clear - pi_rear_wall_t;
    yc_r = outer_y_rear + pi_cradle_block / 2;
    for (sx = [-1, 1]) {
        // Thickened longitudinal side rail (x = 50.5..58.5, clear of floor slot
        // x = +/-50) ties rear block pad, front pedestal pad, and front corner
        // support wedge; one lateral band ties pedestal -> rail -> side ring.
        linear_extrude(h) {
            translate([sx * 65.25, -30.0])
                square([29.5, 62.0], center = true);
            // Rear shelf block pad (12 x 12)
            translate([sx * (outer_x - pi_cradle_block / 2), yc_r])
                square([pi_cradle_block, pi_cradle_block], center = true);
            // Bridge pad -> rail
            translate([sx * 49.0, yc_r])
                square([5.5, floor_rib_w], center = true);
            // Front pedestal pad
            translate([sx * pi_ped_x, pi_ped_y])
                square([pi_ped_w, pi_ped_d], center = true);
            // Single continuous lateral tie: pedestal pad -> rail -> side ring
            translate([sx * 61.25, pi_ped_y])
                square([38.5, floor_rib_w], center = true);
        }
    }
    // Pads under neck bolts
    for (mx = [-1, 1], my = [-1, 1])
        linear_extrude(h)
        translate([mx * 65.0, my * 40.0]) circle(r = neck_keep_r, $fn = 40);
}

module floor_cutout_solid() {
    // 8 mm perimeter flange + keep shapes; cut through full 1.6 mm floor slab only.
    cut_h = wall + 0.8;
    translate([0, 0, -0.5])
    difference() {
        linear_extrude(cut_h)
            oct_profile_2d(
                w_bot - 2 * floor_ring_w,
                y_rear_bot + floor_ring_w,
                y_front_bot - floor_ring_w,
                bevel_bot - floor_ring_w,
                bevel_bot - floor_ring_w
            );
        translate([0, 0, -0.2])
            floor_keep_solids(cut_h + 0.4);
    }
}

// ============================================================================
// REAR USB-C / MICRO-HDMI WINDOWS, BATTERY PASS-THROUGH & COOLING SLOTS
// ============================================================================

module rear_window(w, h, x, z) {
    translate([x, y_rear_bot + 0.5, z])
        cube([w, 6.0, h], center = true);
}

module rear_io_and_exhaust() {
    // Flat Pi 5 rear short-edge ports: board 85 mm wide inside 88.2 mm case.
    // One continuous wide-open bay for USB-C power + 2x micro-HDMI (no separators):
    // x = -40.5..+5.5 mm, z = 14..34 mm. Ports sit above the old z=15..25 bay,
    // behind the strip between the bay top and lower vent tips; this raises the
    // top edge 9 mm (and bottom edge 10 mm) to expose the real port plane.
    rear_window(46.0, 20.0, -17.5, 24.0);

    // Lower rear motor-battery pass-through (clear of flat Pi envelope x=+/-44.5)
    translate([58.0, y_rear_bot, 14.0])
        rotate([90, 0, 0]) teardrop_hole(11.0, 18.0);

    // Clean aligned row of 5 wide 45 deg chamfered exhaust slots above the port bay:
    // z = 38..66 mm (4 mm solid bridge above bay top z=34), no merged comb shape.
    for (ix = [-2 : 2]) {
        translate([ix * 16.0, y_rear_bot, 52.0])
            rotate([90, 0, 0])
            linear_extrude(18.0, center = true)
            chamfered_slot_2d(8.0, 28.0);
    }
}

module side_intake_exhaust_vents() {
    for (side = [-1, 1]) {
        for (iy = [-1, 0, 1]) {
            translate([side * (w_mid / 2), -14.0 + iy * 16.0, 22.0])
                rotate([0, 90, 0]) rotate([0, 0, 90])
                linear_extrude(18.0, center = true)
                chamfered_slot_2d(7.5, 22.0);
        }
    }
    vent_side = -btn_side;
    for (iy = [-1, 0, 1]) {
        translate([vent_side * (w_split / 2 + 2.0), btn_center_y + iy * 14.0, btn_center_z])
            rotate([0, 90, 0]) rotate([0, 0, 90])
            linear_extrude(18.0, center = true)
            chamfered_slot_2d(7.0, 28.0);
    }
}

// ============================================================================
// INTEGRATED CALISTO 3200 45-DEG SELF-CENTERING FUNNEL (DIRECTLY ON PRINT_LID)
// ============================================================================

// Calisto 3200 deeper tape seat (all slopes <= 45 deg from vertical when lid
// is printed upside-down; no flat horizontal shelf):
//   z_roof-7.5..z_roof-3.0: red base flare 98.4 -> 106.0 (+0.8 clearance)
//   z_roof-3.0..z_roof:     silver band 106.0 -> 108.0 (+0.8 clearance)
//   below seat: conical stop rim at 98.4 narrowing to 81.4 at split
module calisto_funnel_solid(z_roof = head_h) {
    z_seat = z_roof - dock_seat_depth;          // speaker bottom = 100.5
    // Outer wall radii stay <= 45 deg from vertical when flipped for printing
    translate([0, 0, z_roof - dock_socket_depth])
        cylinder(d1 = 86.6, d2 = 103.6, h = 8.5);   // z=92..100.5 (45 deg)
    translate([0, 0, z_seat])
        cylinder(d1 = 103.6, d2 = 111.2, h = speaker_base_h); // z=100.5..105
    translate([0, 0, z_roof - speaker_silver_insert])
        cylinder(d1 = 111.2, d2 = 113.2, h = speaker_silver_insert); // z=105..108
}

module calisto_funnel_bore(z_roof = head_h) {
    z_seat = z_roof - dock_seat_depth;          // 100.5
    d0 = speaker_base_dia + 2 * dock_clear;     // 99.2 at bottom of red base
    d1 = speaker_silver_start_dia + 2 * dock_clear; // 106.8 at silver start
    d2 = speaker_silver_3mm_dia + 2 * dock_clear;   // 108.8 at roof
    d_stop_bot = 81.4;                          // at split z=92
    // Main socket segments
    translate([0, 0, z_seat])
        cylinder(d1 = d0, d2 = d1, h = speaker_base_h); // 100.5..105
    translate([0, 0, z_roof - speaker_silver_insert])
        cylinder(d1 = d1, d2 = d2, h = speaker_silver_insert); // 105..108
    // Lower stop cone: rim D98.4 at z=100.5 narrowing at ~44 deg to split
    translate([0, 0, z_roof - dock_socket_depth])
        cylinder(d1 = d_stop_bot, d2 = speaker_base_dia, h = 8.5);
    // Clean cuts above roof / below split
    translate([0, 0, z_roof]) cylinder(d = d2, h = 1.5);
    translate([0, 0, z_roof - dock_socket_depth - 1.2])
        cylinder(d = d_stop_bot, h = 1.3);
}

module lid_usb_drop_port() {
    dx = max(0, (usb_port_w - usb_port_d) / 2);
    translate([usb_port_x, usb_port_y, head_h])
    rotate([0, 0, -35])
    hull() {
        translate([-dx, 0, 0]) cylinder(d = usb_port_d, h = 16, center = true);
        translate([ dx, 0, 0]) cylinder(d = usb_port_d, h = 16, center = true);
    }
}

module lid_shoulder_vents() {
    for (iy = [-1, 0, 1]) {
        translate([63.0, dock_y + iy * 16.0, head_h])
            linear_extrude(14, center = true)
            chamfered_slot_2d(6.5, 11.0);
    }
}

// ============================================================================
// PART 1: BASE UNIT (PRINTS UPRIGHT ON Z=0, ZERO SUPPORTS)
// ============================================================================

module base_unit() {
    color("#3a4554")
    difference() {
        union() {
            difference() {
                intersection() {
                    head_hull_outer(0);
                    translate([0, 0, split_z / 2]) cube([300, 300, split_z], center = true);
                }
                head_hull_outer(wall);
            }

            visor_bezel_frame_base();

            intersection() {
                corner_magnet_brackets_base();
                head_hull_outer(0);
                translate([0, 0, split_z / 2]) cube([300, 300, split_z], center = true);
            }

            neck_mounting_pads();
            cam_plate_bosses_base();
            intersection() {
                floor_keep_solids(floor_h);
                head_hull_outer(0);
            }
            flat_pi_cradle();
            display_rails_tilted();
        }

        neck_mount_holes();
        magnet_holes_base();
        cam_plate_mount_holes_base();
        front_display_and_forehead_cutout();
        button_pod_mount_cutouts();
        rear_io_and_exhaust();
        side_intake_exhaust_vents();
        floor_cutout_solid();

        translate([0, 0, -25]) cube([300, 300, 50], center = true);
    }
}

// ============================================================================
// PART 2: MAGNETIC CROWN LID WITH INTEGRATED CALISTO DOCK (UPSIDE-DOWN ON Z=0)
// ============================================================================

module lid_unit() {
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
                translate([0, dock_y, 0]) calisto_funnel_solid(head_h);
                head_hull_outer(0);
                translate([0, 0, split_z + 100]) cube([300, 300, 200], center = true);
            }

            lid_shear_lip();
            lid_front_brow();
        }

        translate([0, dock_y, 0]) calisto_funnel_bore(head_h);
        lid_usb_drop_port();
        lid_shoulder_vents();
        magnet_holes_lid();
    }
}

// ============================================================================
// FAST SPLIT FIT COUPONS (TEST_CALISTO, TEST_CAM - solid PLA)
// ============================================================================

module test_calisto_coupon() {
    // Exact new deeper Calisto 3200 socket ring (prints upside-down like the lid;
    // tests red-base seat + 3 mm silver entry + 7.5 mm side wall / tape clearance).
    color("#F5A623")
    difference() {
        calisto_funnel_solid(head_h);
        calisto_funnel_bore(head_h);
    }
}

module test_cam_coupon() {
    // Compact forehead-wall + 90 x 28 mm opening + 2x M2.5 boss coupon for
    // PRINT_CAM_PLATE. Prints 100% flat on Z=0 (front wall down z=0..1.6,
    // bosses grow +Z to z=7.6). Verifies screw alignment, boss thread feel,
    // camera housing clearance in the 90 mm opening, and display PCB slide width.
    slab_w = cam_plate_w;                 // 104.0 mm
    slab_h = 44.0;
    color("#F5A623")
    difference() {
        union() {
            // 1.6 mm forehead wall slab, outer face on Z=0
            translate([0, 0, wall / 2])
                cube([slab_w, slab_h, wall], center = true);
            // 2x M2.5 bosses behind the wall (6.0 mm long, d=7.0, 0.2 mm embedded)
            for (sx = [-1, 1]) {
                translate([sx * cam_screw_dx, 0, wall - 0.2])
                    cylinder(d = cam_boss_d, h = cam_boss_len + 0.2, $fn = 32);
            }
        }
        // Clear 90 x 28 mm forehead opening
        translate([0, 0, wall / 2])
            cube([cam_bay_w, split_z - forehead_z, wall + 2.0], center = true);
        // Clearance through wall + blind pilot in bosses (0.6 mm tip cap)
        for (sx = [-1, 1]) {
            translate([sx * cam_screw_dx, 0, wall / 2])
                cylinder(d = cam_screw_clear_d, h = wall + 2.0, center = true, $fn = 24);
            translate([sx * cam_screw_dx, 0, wall + (cam_boss_len - 0.6) / 2])
                cylinder(d = cam_pilot_d, h = cam_boss_len - 0.6, $fn = 24);
        }
    }
}

// ============================================================================
// HARDWARE MOCKUPS (EXACT CALIPERED ENVELOPES)
// ============================================================================

module calisto_mockup_geom() {
    translate([0, dock_y, head_h - dock_seat_depth]) {
        // Red rubber base flares 98.4 -> 106 over 4.5 mm
        cylinder(d1 = speaker_base_dia, d2 = speaker_silver_start_dia, h = speaker_base_h);
        // Silver band start: 106 -> 108 over first 3 mm (inserted), then upper body
        translate([0, 0, speaker_base_h])
            cylinder(d1 = speaker_silver_start_dia, d2 = speaker_silver_3mm_dia, h = speaker_silver_insert);
        translate([0, 0, speaker_base_h + speaker_silver_insert])
            cylinder(d = speaker_dia, h = speaker_h - speaker_base_h - speaker_silver_insert);
    }
}

module hardware_mockups_geom(include_speaker = true) {
    if (include_speaker) calisto_mockup_geom();

    // 3.5" SPI Display PCB on lower 8.5 deg tilted visor
    translate([0, visor_y_at(disp_center_z), disp_center_z])
        rotate([visor_tilt, 0, 0])
        translate([0, -wall - disp_pcb_thick / 2 - 0.8, 0])
        cube([disp_pcb_w, disp_pcb_thick, disp_pcb_h], center = true);

    // Camera Module 3 PCB seated inside front forehead plate housing (cam_z = 78.0 mm)
    translate([0, cam_plate_front_y - cam_front_stop_d - cam_pcb_thick / 2, cam_z])
        cube([cam_pcb_w, cam_pcb_thick, cam_pcb_h], center = true);

    // RPi 5 + NVMe + Armor Heatsink (Flat Horizontal: 89 x 58 x 30 mm)
    translate([rpi_center_x, rpi_center_y, rpi_bottom_z + rpi_thick / 2])
        cube([rpi_len, rpi_wid, rpi_thick], center = true);

    // Rigid GPIO Expander + Blue Breakout Stack (62 x 38 x 30.1 mm above Armor)
    translate([exp_center_x, exp_center_y, (exp_bottom_z + exp_top_z) / 2])
        cube([exp_w, exp_d, exp_h], center = true);

    // 8 Push Buttons V1.1 PCB seated in external button pod + front Dupont envelope
    btn_local_frame() {
        translate([(btn_pcb_x_back + btn_pcb_x_front) / 2, 0, 0])
            cube([btn_pcb_thick, btn_pcb_w, btn_pcb_h], center = true);
        translate([btn_pcb_x_front - 2.0, 0, -11.0])
            cube([4.0, 23.0, 10.0], center = true);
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
    button_pod_assembly();
    camera_forehead_plate();
    lid_unit();
    if (show_mockups) hardware_mockups(true);
}
else if (render_mode == "INTERNALS") {
    base_unit();
    button_pod_assembly();
    camera_forehead_plate();
    if (show_mockups) hardware_mockups(false);
}
else if (render_mode == "EXPLODED") {
    base_unit();
    btn_local_frame() translate([-28, 0, 0]) button_pod_local();
    translate([0, 30, 0]) camera_forehead_plate();
    translate([0, 0, 74]) lid_unit();
    if (show_mockups) {
        % translate([0, 0, 114]) calisto_mockup_geom();
    }
}
else if (render_mode == "SECTION_X") {
    difference() {
        union() {
            base_unit();
            button_pod_assembly();
            camera_forehead_plate();
            lid_unit();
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
else if (render_mode == "PRINT_LID") {
    translate([0, 0, head_h]) rotate([180, 0, 0]) lid_unit();
}
else if (render_mode == "PRINT_CAM_PLATE") {
    // Lies 100% FLAT FACE-DOWN on Z=0: outer plate face y=cam_plate_front_y -> z=0,
    // rear camera housing grows +Z; centered in Y around plate midpoint.
    plate_zc = (cam_plate_z_bot + cam_plate_z_top) / 2;
    translate([0, -plate_zc, cam_plate_front_y])
        rotate([-90, 0, 0])
        camera_forehead_plate();
}
else if (render_mode == "PRINT_BTN_POD") {
    // Lies flat face-down: outer bezel face on Z=0, tray walls grow +Z.
    translate([0, 0, -btn_plate_x_out])
        rotate([0, -90, 0])
        button_pod_local();
}
else if (render_mode == "TEST_CALISTO") {
    // Print upside-down like the lid: roof face on Z=0, socket grows +Z.
    translate([0, 0, head_h])
        rotate([180, 0, 0])
        test_calisto_coupon();
}
else if (render_mode == "TEST_CAM") {
    test_cam_coupon();
}
