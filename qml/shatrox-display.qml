import QtQuick 2.15
import QtQuick.Controls 2.15

ApplicationWindow {
    id: root
    visible: true
    width: 480
    height: 320
    title: "Shatrox"
    color: "#000000"

    // Head V2.3 mounts the 3.5" display rotated 180 deg in its tilted front
    // rails (ribbon/header edge at top for cable clearance). Rotate the whole
    // UI as one unit; set to 0 to roll back to the original upright mounting.
    readonly property int displayRotation: 180

    // Brand boot badge (Rox app icon) fades out into the live face
    property real splashOpacity: 1.0

    // Palette: Tactile Amber (brand palette sourced from brand/README.md)
    readonly property color colBg: "#000000"
    readonly property color colAmber: "#F5B82E"
    readonly property color colAmberBright: "#FFE08A"
    readonly property color colAmberDim: "#5C4A20"
    readonly property color colAccent: "#FF7A2F"
    readonly property color colHud: "#8E8472"
    readonly property color colText: "#F4EFE6"
    readonly property color colTextMuted: "#9C9486"
    readonly property color colDrawerBg: "#0E0D0A"

    // Channel 1: Speech / Interaction / Expression (/run/ai-robot/state.json)
    property string rawState: "wake_listening"
    property string statusText: ""
    property string currentQuestion: ""
    property string currentAnswer: ""
    property bool hasStateJson: false
    property real lastEventTs: 0

    // Channel 2: Motion & Obstacle Reflexes (/run/ai-robot/motion.json)
    property string motionAction: "stopped"
    property string motionObstacle: "none"
    property bool obstacleAlertActive: false

    // Transient overrides & timers
    property bool holdingQA: false
    property string lastStateSeen: "wake_listening"
    property bool isLaughing: false
    property bool isConfused: false
    property bool volHighlight: false

    // Pairing overlay state (/run/ai-robot/pairing.json)
    property bool pairingActive: false
    property string pairingState: "idle"
    property string pairingCode: ""
    property string pairingQrSource: ""
    property string pairingSafetyCode: ""
    property string pairingRobotName: "Shatrox"
    property string pairingPhoneName: ""
    property string pairingMessage: ""
    property real pairingExpiresAt: 0
    property int pairingRemainingSeconds: 0

    // Organic motion state
    property real gazeX: 0
    property real gazeY: 0
    property real breathOffset: 0
    property real blinkProgress: 0
    property bool doubleBlinkPending: false
    property int waveTick: 0

    // Normalized visual mode
    readonly property string faceMode: {
        if (rawState === "shutdown") return "shutdown"
        if (isLaughing) return "laugh"
        if (rawState === "happy_speaking") return "happy_speaking"
        if (holdingQA && (currentAnswer !== "" || currentQuestion !== "")) return "qa_hold"
        if (rawState === "wake_detected" || rawState === "listening" || rawState === "follow_up") return "listening"
        if (rawState === "thinking_filler") return "thinking_filler"
        if (rawState === "transcribing" || rawState === "answering") return "thinking"
        if (rawState === "speaking") return "speaking"
        if (rawState === "searching" || rawState === "approaching") return "searching"
        if (rawState === "camera") return "camera"
        if (isConfused) return "confused"
        if (holdingQA && (currentAnswer !== "" || currentQuestion !== "")) return "qa_hold"
        if (obstacleAlertActive) return "obstacle"
        if (motionAction !== "stopped") return "moving"
        return "idle"
    }

    // Active eye color (burnt-orange alert flash on obstacle, dim amber on shutdown)
    readonly property color eyeColor: {
        if (obstacleAlertActive && faceMode !== "laugh" && faceMode !== "shutdown") return colAccent
        if (faceMode === "shutdown") return "#B8841E"
        return colAmber
    }

    // Drawer layout mode
    readonly property string drawerMode: {
        if (faceMode === "speaking" || faceMode === "qa_hold") return "full"
        if (faceMode === "listening" || faceMode === "thinking" || faceMode === "thinking_filler" ||
            faceMode === "searching" || faceMode === "happy_speaking" || faceMode === "shutdown") return "compact"
        return "none"
    }

    readonly property real targetDrawerHeight: {
        if (drawerMode === "full") return 170
        if (drawerMode === "compact") return 76
        return 0
    }

    readonly property real eyeScale: {
        if (drawerMode === "full") return 0.50
        if (drawerMode === "compact") return 0.72
        return 1.0
    }

    readonly property real faceCenterY: {
        if (drawerMode === "full") return 86
        if (drawerMode === "compact") return 122
        return 148
    }

    readonly property real eyeBaseW: {
        var base = 156
        if (faceMode === "listening" || faceMode === "obstacle") base = 166
        return base * eyeScale
    }

    readonly property real eyeBaseH: {
        var base = 148
        if (faceMode === "listening" || faceMode === "obstacle") base = 160
        return base * eyeScale
    }

    readonly property real eyeSpacing: {
        if (drawerMode === "full") return 160
        if (drawerMode === "compact") return 194
        return 224
    }

    // Per-eye eyelid ratios (supports asymmetric expressions like confused)
    readonly property real targetTopLidLeft: {
        if (faceMode === "shutdown") return 0.78
        if (faceMode === "confused") return 0.0
        if (faceMode === "thinking" || faceMode === "thinking_filler") return 0.27
        if (faceMode === "searching") return 0.22
        if (faceMode === "moving" && motionAction === "moving_backward") return 0.24
        if (faceMode === "moving" && motionAction === "moving_forward") return 0.14
        return 0.0
    }

    readonly property real targetTopLidRight: {
        if (faceMode === "shutdown") return 0.78
        if (faceMode === "confused") return 0.34
        return targetTopLidLeft
    }

    readonly property real targetBotLid: {
        if (faceMode === "speaking" || faceMode === "qa_hold") return 0.20
        if (faceMode === "moving" && motionAction === "moving_backward") return 0.16
        if (faceMode === "listening") return 0.08
        return 0.0
    }

    readonly property real targetBrowTiltLeft: {
        if (faceMode === "shutdown") return -6
        if (faceMode === "confused") return 0
        if (faceMode === "searching") return 11
        if (faceMode === "moving" && motionAction === "moving_forward") return 6
        if (faceMode === "thinking" || faceMode === "thinking_filler") return -7
        return 0
    }

    readonly property real targetBrowTiltRight: {
        if (faceMode === "shutdown") return 6
        if (faceMode === "confused") return 14
        return -targetBrowTiltLeft
    }

    readonly property bool isTalkingAnimActive: (
        faceMode === "listening" ||
        faceMode === "speaking" ||
        faceMode === "thinking_filler" ||
        faceMode === "happy_speaking"
    )

    function triggerLaugh() {
        isLaughing = true
        laughTimer.restart()
        laughBounce.restart()
    }

    function triggerConfused() {
        isConfused = true
        confusedTimer.restart()
        root.gazeX = 18
        root.gazeY = -8
    }

    function updateMotionGaze() {
        if (motionObstacle === "left") {
            root.gazeX = -34
            root.gazeY = 6
        } else if (motionObstacle === "right") {
            root.gazeX = 34
            root.gazeY = 6
        } else if (motionObstacle === "both") {
            root.gazeX = 0
            root.gazeY = 10
        } else if (motionAction === "turning_left") {
            root.gazeX = -36
            root.gazeY = 0
        } else if (motionAction === "turning_right") {
            root.gazeX = 36
            root.gazeY = 0
        } else if (motionAction === "moving_forward") {
            root.gazeX = 0
            root.gazeY = -4
        } else if (motionAction === "moving_backward") {
            root.gazeX = (root.gazeX >= 0 ? -24 : 24)
            root.gazeY = 6
        } else if (motionAction === "stopped" && faceMode === "idle") {
            root.gazeX = 0
            root.gazeY = 0
        }
    }

    function applyStateUpdate(newState, newText, newQuestion, newAnswer, eventName, eventTs) {
        var prev = lastStateSeen
        lastStateSeen = newState
        rawState = newState
        statusText = newText || ""

        if (newQuestion && newQuestion !== "") {
            currentQuestion = newQuestion
        }
        if (newAnswer && newAnswer !== "") {
            currentAnswer = newAnswer
        }

        if (eventName === "confused" && eventTs && eventTs > lastEventTs) {
            lastEventTs = eventTs
            triggerConfused()
        }

        if (newState === "wake_detected" || newState === "listening" || newState === "camera") {
            holdingQA = false
            isConfused = false
            postSpeechHoldTimer.stop()
            if (newState === "listening" || newState === "wake_detected") {
                currentQuestion = ""
                currentAnswer = ""
            }
        } else if (newState === "follow_up") {
            isConfused = false
            // Keep the just-spoken answer readable during the 5s follow-up window
            // if a post-speech Q&A hold is active.
            if (!holdingQA && (currentAnswer !== "" || currentQuestion !== "")) {
                holdingQA = true
                postSpeechHoldTimer.restart()
            }
        } else if (newState === "speaking" || newState === "happy_speaking") {
            holdingQA = false
            isConfused = false
            postSpeechHoldTimer.stop()
            if (newState === "happy_speaking") {
                laughBounce.restart()
            }
        } else if ((newState === "wake_listening" || newState === "idle") && prev === "speaking") {
            if (currentAnswer !== "" || currentQuestion !== "") {
                holdingQA = true
                postSpeechHoldTimer.restart()
            }
        } else if (newState === "wake_listening" || newState === "idle") {
            if (!holdingQA) {
                currentQuestion = ""
                currentAnswer = ""
            }
        }
    }

    // Hold Q&A readable for 6s after speaking completes, then collapse to full-face idle
    Timer {
        id: postSpeechHoldTimer
        interval: 6000
        running: false
        repeat: false
        onTriggered: {
            holdingQA = false
            if (rawState === "wake_listening" || rawState === "idle") {
                currentQuestion = ""
                currentAnswer = ""
            }
        }
    }

    Timer {
        id: laughTimer
        interval: 1800
        running: false
        repeat: false
        onTriggered: isLaughing = false
    }

    Timer {
        id: confusedTimer
        interval: 1500
        running: false
        repeat: false
        onTriggered: {
            isConfused = false
            if (root.faceMode === "idle") {
                root.gazeX = 0
                root.gazeY = 0
            }
        }
    }

    Timer {
        id: volHighlightTimer
        interval: 1500
        running: false
        repeat: false
        onTriggered: volHighlight = false
    }

    Timer {
        id: obstacleAlertTimer
        interval: 1800
        running: false
        repeat: false
        onTriggered: {
            if (root.motionAction === "stopped") {
                root.obstacleAlertActive = false
                if (root.faceMode === "idle") {
                    root.gazeX = 0
                    root.gazeY = 0
                }
            }
        }
    }

    // ============================================================
    // FACE LAYER (Full screen, smoothly lifts when drawer opens)
    // ============================================================
    Item {
        id: faceLayer
        anchors.fill: parent

        property real animCenterY: root.faceCenterY
        Behavior on animCenterY {
            NumberAnimation { duration: 240; easing.type: Easing.OutCubic }
        }

        property real animGazeX: root.gazeX
        property real animGazeY: root.gazeY
        Behavior on animGazeX {
            NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
        }
        Behavior on animGazeY {
            NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
        }

        property real laughOffsetY: 0
        SequentialAnimation {
            id: laughBounce
            loops: 3
            NumberAnimation { target: faceLayer; property: "laughOffsetY"; to: -8; duration: 110; easing.type: Easing.OutQuad }
            NumberAnimation { target: faceLayer; property: "laughOffsetY"; to: 4; duration: 110; easing.type: Easing.InOutQuad }
            NumberAnimation { target: faceLayer; property: "laughOffsetY"; to: 0; duration: 100; easing.type: Easing.OutQuad }
        }

        // Reusable Expressive Squircle Eye Component
        Component {
            id: robotEyeComp

            Item {
                id: eyeRoot
                property bool isLeft: true
                property real targetW: root.eyeBaseW
                property real targetH: root.eyeBaseH

                width: targetW
                height: targetH
                Behavior on width { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
                Behavior on height { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }

                readonly property bool showHappyArc: (root.faceMode === "laugh" || root.faceMode === "happy_speaking")

                // Normal / expressive luminous amber eye
                Item {
                    anchors.fill: parent
                    visible: !eyeRoot.showHappyArc

                    // Soft outer glow halo (zero shader cost)
                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width + 10
                        height: parent.height + 10
                        radius: (parent.width * 0.28) + 4
                        color: root.eyeColor
                        opacity: 0.14
                        Behavior on color { ColorAnimation { duration: 160 } }
                    }

                    // Main solid squircle
                    Rectangle {
                        id: eyeBody
                        anchors.fill: parent
                        radius: width * 0.28
                        color: root.eyeColor
                        Behavior on color { ColorAnimation { duration: 160 } }

                        // Subtle top-left specular glint
                        Rectangle {
                            x: parent.width * 0.16
                            y: parent.height * 0.14
                            width: parent.width * 0.26
                            height: parent.height * 0.17
                            radius: height * 0.45
                            color: root.colAmberBright
                            opacity: 0.30
                        }
                    }

                    // Expressive top eyelid (per-eye ratio & angle for thinking/searching/confused/shutdown)
                    Rectangle {
                        id: exprTopLid
                        property real lidRatio: eyeRoot.isLeft ? root.targetTopLidLeft : root.targetTopLidRight
                        Behavior on lidRatio { NumberAnimation { duration: root.faceMode === "shutdown" ? 900 : 200; easing.type: Easing.OutCubic } }

                        property real browAngle: eyeRoot.isLeft ? root.targetBrowTiltLeft : root.targetBrowTiltRight
                        Behavior on browAngle { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }

                        width: parent.width + 44
                        height: parent.height * 0.90
                        x: -22
                        y: -height + (parent.height * lidRatio)
                        color: root.colBg
                        rotation: browAngle
                        transformOrigin: Item.Bottom
                        visible: lidRatio > 0.01
                    }

                    // Expressive bottom curved eyelid (warm speaking / backward cautious squint)
                    Rectangle {
                        id: exprBotLid
                        property real lidRatio: root.targetBotLid
                        Behavior on lidRatio { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

                        width: parent.width * 1.36
                        height: parent.height * 0.90
                        radius: width * 0.5
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: parent.height - (parent.height * lidRatio)
                        color: root.colBg
                        visible: lidRatio > 0.01
                    }

                    // Fast blink eyelid
                    Rectangle {
                        width: parent.width + 12
                        height: (parent.height + 12) * root.blinkProgress
                        x: -6
                        y: -6
                        color: root.colBg
                        visible: root.blinkProgress > 0.01
                    }
                }

                // Joyful curved ^ ^ happy eye (laugh & K4 fun sound)
                Canvas {
                    id: laughEyeCanvas
                    anchors.centerIn: parent
                    width: parent.width + 20
                    height: parent.height + 20
                    visible: eyeRoot.showHappyArc

                    onVisibleChanged: if (visible) requestPaint()
                    onWidthChanged: if (visible) requestPaint()
                    onHeightChanged: if (visible) requestPaint()

                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.reset()
                        var cx = width / 2
                        var cy = height / 2
                        var r = Math.min(width, height) * 0.36

                        // Thick happy ^ arc
                        ctx.strokeStyle = "#F5B82E"
                        ctx.lineWidth = Math.max(12, height * 0.12)
                        ctx.lineCap = "round"
                        ctx.beginPath()
                        ctx.arc(cx, cy + height * 0.14, r, Math.PI * 1.15, Math.PI * 1.85)
                        ctx.stroke()

                        // Subtle warm cheek dot
                        ctx.fillStyle = "rgba(255, 122, 47, 0.58)"
                        ctx.beginPath()
                        var cheekX = eyeRoot.isLeft ? cx - r * 0.65 : cx + r * 0.65
                        ctx.ellipse(cheekX - 12, cy + height * 0.14, 24, 10)
                        ctx.fill()
                    }
                }
            }
        }

        // Left Eye instance
        Loader {
            id: leftEyeLoader
            sourceComponent: robotEyeComp
            x: (root.width / 2) - (root.eyeSpacing / 2) - (item ? item.width / 2 : 78) + (faceLayer.animGazeX * root.eyeScale)
            y: faceLayer.animCenterY - (item ? item.height / 2 : 74) + (faceLayer.animGazeY * root.eyeScale) + root.breathOffset + faceLayer.laughOffsetY
            onLoaded: item.isLeft = true
        }

        // Right Eye instance
        Loader {
            id: rightEyeLoader
            sourceComponent: robotEyeComp
            x: (root.width / 2) + (root.eyeSpacing / 2) - (item ? item.width / 2 : 78) + (faceLayer.animGazeX * root.eyeScale)
            y: faceLayer.animCenterY - (item ? item.height / 2 : 74) + (faceLayer.animGazeY * root.eyeScale) + root.breathOffset + faceLayer.laughOffsetY
            onLoaded: item.isLeft = false
        }

        // Expressive resting / obstacle / confused / laugh mouth (hidden when drawer opens)
        Canvas {
            id: mouthArc
            width: 140
            height: 52
            x: (root.width - width) / 2 + (faceLayer.animGazeX * 0.28)
            y: (root.faceMode === "laugh" ? 236 : 242) + root.breathOffset * 0.5 + faceLayer.laughOffsetY
            opacity: root.drawerMode === "none" ? 1.0 : 0.0
            visible: opacity > 0.02

            Behavior on opacity { NumberAnimation { duration: 180 } }

            property string mouthStyle: {
                if (root.faceMode === "laugh") return "laugh"
                if (root.faceMode === "obstacle") return "startled"
                if (root.faceMode === "confused") return "confused"
                return "idle"
            }
            onMouthStyleChanged: requestPaint()
            Component.onCompleted: requestPaint()

            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                ctx.lineCap = "round"
                if (mouthStyle === "laugh") {
                    ctx.strokeStyle = "#F5B82E"
                    ctx.lineWidth = 8
                    ctx.beginPath()
                    ctx.arc(width / 2, -2, 46, Math.PI * 0.14, Math.PI * 0.86)
                    ctx.stroke()
                } else if (mouthStyle === "startled") {
                    // Compact startled 'o' mouth on obstacle detection
                    ctx.strokeStyle = "#FF7A2F"
                    ctx.lineWidth = 5
                    ctx.beginPath()
                    ctx.ellipse(width / 2 - 14, 14, 28, 22)
                    ctx.stroke()
                } else if (mouthStyle === "confused") {
                    // Slight puzzled slanted line
                    ctx.strokeStyle = "#F5B82E"
                    ctx.lineWidth = 5
                    ctx.beginPath()
                    ctx.moveTo(width / 2 - 26, 28)
                    ctx.lineTo(width / 2 + 26, 20)
                    ctx.stroke()
                } else {
                    ctx.strokeStyle = "#9A7424"
                    ctx.lineWidth = 5
                    ctx.beginPath()
                    ctx.arc(width / 2, 4, 38, Math.PI * 0.17, Math.PI * 0.83)
                    ctx.stroke()
                }
            }
        }

        // Full-face touch handler (fallback alongside IRQ monitor)
        MouseArea {
            anchors.fill: parent
            z: 5
            onClicked: {
                console.log("Face tapped - laughing!")
                root.triggerLaugh()
            }
        }
    }

    // ============================================================
    // MINIMAL CORNER HUD (Temp left, State center, Speaker Vol right)
    // ============================================================
    Item {
        id: topHud
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 30
        z: 20

        // Top-left: Thermal dot + CPU temperature
        Row {
            anchors.left: parent.left
            anchors.leftMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            spacing: 7

            Rectangle {
                width: 8
                height: 8
                radius: 4
                color: cpuTempMonitor.tempColor
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: Math.round(cpuTempMonitor.temperature) + "C"
                font.family: "Monospace"
                font.pixelSize: 14
                font.bold: true
                color: cpuTempMonitor.temperature >= 60 ? cpuTempMonitor.tempColor : root.colHud
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        // Top-center: Subtle active state badge (hidden during idle)
        Text {
            anchors.centerIn: parent
            visible: root.faceMode !== "idle" && root.faceMode !== "qa_hold"
            text: {
                if (root.faceMode === "shutdown") return "SHUTDOWN"
                if (root.faceMode === "listening") return "LISTENING"
                if (root.faceMode === "thinking" || root.faceMode === "thinking_filler") return "THINKING"
                if (root.faceMode === "speaking") return "SPEAKING"
                if (root.faceMode === "happy_speaking" || root.faceMode === "laugh") return "HAPPY"
                if (root.faceMode === "searching") return (root.rawState === "approaching" ? "APPROACHING" : "SEARCHING")
                if (root.faceMode === "camera") return "CAMERA"
                if (root.faceMode === "confused") return "HUH?"
                if (root.faceMode === "obstacle") return "OBSTACLE"
                if (root.faceMode === "moving") {
                    if (root.motionAction === "exploring") return "EXPLORING"
                    if (root.motionAction === "turning_left") return "TURN LEFT"
                    if (root.motionAction === "turning_right") return "TURN RIGHT"
                    if (root.motionAction === "moving_backward") return "REVERSING"
                    return "MOVING"
                }
                return ""
            }
            font.family: "Monospace"
            font.pixelSize: 12
            font.bold: true
            font.letterSpacing: 1.2
            color: (root.faceMode === "listening" || root.faceMode === "camera" || root.faceMode === "obstacle" || root.faceMode === "shutdown")
                   ? root.colAccent : root.colAmber
        }

        // Top-right: Crisp speaker cone + sound-wave arcs + percent (flashes amber on change)
        Row {
            anchors.right: parent.right
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6

            readonly property color activeVolColor: {
                if (root.volHighlight) return root.colAmber
                if (volumeMonitor.volumePercent > 85) return volumeMonitor.volumeColor
                return root.colHud
            }

            Canvas {
                id: speakerIcon
                width: 22
                height: 16
                anchors.verticalCenter: parent.verticalCenter

                property real pct: volumeMonitor.volumePercent
                property color strokeCol: parent.activeVolColor
                onPctChanged: requestPaint()
                onStrokeColChanged: requestPaint()
                Component.onCompleted: requestPaint()

                onPaint: {
                    var ctx = getContext("2d")
                    ctx.reset()
                    var col = strokeCol.toString()
                    ctx.fillStyle = col
                    ctx.strokeStyle = col
                    ctx.lineCap = "round"
                    ctx.lineWidth = 1.8

                    // Speaker cone silhouette
                    ctx.beginPath()
                    ctx.moveTo(1, 5.5)
                    ctx.lineTo(4.5, 5.5)
                    ctx.lineTo(9.5, 2)
                    ctx.lineTo(9.5, 14)
                    ctx.lineTo(4.5, 10.5)
                    ctx.lineTo(1, 10.5)
                    ctx.closePath()
                    ctx.fill()

                    if (pct <= 0) {
                        // Mute X
                        ctx.beginPath()
                        ctx.moveTo(13, 5)
                        ctx.lineTo(19, 11)
                        ctx.moveTo(19, 5)
                        ctx.lineTo(13, 11)
                        ctx.stroke()
                    } else {
                        // 1 to 3 sound wave arcs based on level
                        if (pct >= 1) {
                            ctx.beginPath()
                            ctx.arc(10, 8, 3.6, -0.68, 0.68)
                            ctx.stroke()
                        }
                        if (pct >= 34) {
                            ctx.beginPath()
                            ctx.arc(10, 8, 6.8, -0.72, 0.72)
                            ctx.stroke()
                        }
                        if (pct >= 67) {
                            ctx.beginPath()
                            ctx.arc(10, 8, 10.0, -0.75, 0.75)
                            ctx.stroke()
                        }
                    }
                }
            }

            Text {
                text: Math.round(volumeMonitor.volumePercent) + "%"
                font.family: "Monospace"
                font.pixelSize: 14
                font.bold: true
                color: parent.activeVolColor
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    // ============================================================
    // DYNAMIC BOTTOM Q&A / STATUS DRAWER
    // ============================================================
    Rectangle {
        id: drawer
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: root.targetDrawerHeight
        color: root.colDrawerBg
        clip: true
        visible: height > 1
        z: 15

        Behavior on height {
            NumberAnimation { duration: 240; easing.type: Easing.OutCubic }
        }

        // Crisp 2px top accent rule
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 22
            anchors.rightMargin: 22
            height: 2
            color: (root.faceMode === "listening" || root.faceMode === "shutdown") ? root.colAccent : root.colAmber
        }

        // --- COMPACT MODE: Listening / Thinking / Filler / Searching / Happy-Speak / Shutdown ---
        Item {
            anchors.fill: parent
            anchors.topMargin: 8
            visible: root.drawerMode === "compact"

            // Animated voice bars for Listening, Filler Playback, and Happy Speaking (K4)
            Row {
                id: compactVoiceBars
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
                anchors.topMargin: 6
                height: 26
                spacing: 6
                visible: root.faceMode === "listening" || root.faceMode === "thinking_filler" || root.faceMode === "happy_speaking"

                Repeater {
                    model: 13
                    Rectangle {
                        width: 5
                        radius: 2.5
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.faceMode === "listening" ? root.colAccent : root.colAmber
                        property real envelope: 1.0 - (Math.abs(index - 6) / 6.0) * 0.68
                        height: 5 + Math.abs(Math.sin(root.waveTick * 0.55 + index * 0.72)) * 20 * envelope
                        Behavior on height { NumberAnimation { duration: 85 } }
                    }
                }
            }

            // Sweeping progress bar for Thinking / Searching / Shutdown
            Rectangle {
                id: progressTrack
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
                anchors.topMargin: 14
                width: 240
                height: 4
                radius: 2
                color: root.colAmberDim
                visible: root.faceMode === "thinking" || root.faceMode === "searching" || root.faceMode === "shutdown"

                Rectangle {
                    id: sweepPill
                    width: 72
                    height: 4
                    radius: 2
                    color: root.faceMode === "shutdown" ? root.colAccent : root.colAmber
                    x: 0

                    SequentialAnimation on x {
                        running: progressTrack.visible
                        loops: Animation.Infinite
                        NumberAnimation { from: 0; to: 168; duration: 750; easing.type: Easing.InOutQuad }
                        NumberAnimation { from: 168; to: 0; duration: 750; easing.type: Easing.InOutQuad }
                    }
                }
            }

            // Compact status / filler / K4 caption
            Text {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: 20
                anchors.rightMargin: 20
                anchors.bottomMargin: 12
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                font.family: "Sans"
                font.pixelSize: 15
                font.bold: root.faceMode === "listening" || root.faceMode === "happy_speaking" || root.faceMode === "shutdown"
                color: root.colText
                text: {
                    if (root.statusText !== "") return root.statusText
                    if (root.currentAnswer !== "") return root.currentAnswer
                    if (root.faceMode === "listening") return "Listening..."
                    if (root.faceMode === "thinking" || root.faceMode === "thinking_filler") return "Thinking..."
                    if (root.faceMode === "searching") return "Scanning..."
                    if (root.faceMode === "shutdown") return "Shutting down..."
                    return ""
                }
            }
        }

        // --- FULL MODE: Speaking & Post-Speech Q&A Hold ---
        Item {
            anchors.fill: parent
            anchors.leftMargin: 22
            anchors.rightMargin: 22
            anchors.topMargin: 12
            anchors.bottomMargin: 10
            visible: root.drawerMode === "full"

            // Muted question line
            Text {
                id: questionLabel
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                visible: root.currentQuestion !== ""
                text: "YOU: " + root.currentQuestion
                font.family: "Sans"
                font.pixelSize: 13
                color: root.colTextMuted
                elide: Text.ElideRight
            }

            // Main high-contrast answer area (auto-scrolls smoothly if long)
            Flickable {
                id: answerFlick
                anchors.top: questionLabel.visible ? questionLabel.bottom : parent.top
                anchors.topMargin: questionLabel.visible ? 6 : 2
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: speakBarsRow.top
                anchors.bottomMargin: 8
                clip: true
                contentWidth: width
                contentHeight: answerText.implicitHeight
                flickableDirection: Flickable.VerticalFlick

                Text {
                    id: answerText
                    width: answerFlick.width
                    wrapMode: Text.WordWrap
                    font.family: "Sans"
                    font.pixelSize: 18
                    font.bold: true
                    lineHeight: 1.18
                    color: root.colText
                    text: root.currentAnswer !== "" ? root.currentAnswer : root.statusText

                    onTextChanged: {
                        Qt.callLater(function() {
                            answerFlick.contentY = Math.max(0, answerFlick.contentHeight - answerFlick.height)
                        })
                    }
                }
            }

            // Bottom speaking voice visualizer (active while speaking, calm line during hold)
            Row {
                id: speakBarsRow
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                height: 20
                spacing: 6

                Repeater {
                    model: 13
                    Rectangle {
                        width: 5
                        radius: 2.5
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.faceMode === "speaking" ? root.colAmber : root.colAmberDim
                        property real envelope: 1.0 - (Math.abs(index - 6) / 6.0) * 0.70
                        height: root.faceMode === "speaking"
                                ? (4 + Math.abs(Math.sin(root.waveTick * 0.62 + index * 0.68)) * 16 * envelope)
                                : 3
                        Behavior on height { NumberAnimation { duration: 90 } }
                    }
                }
            }
        }
    }

    // ============================================================
    // CAMERA PHOTO OVERLAY (Viewfinder brackets + 5s auto-hide)
    // ============================================================
    Rectangle {
        id: photoOverlay
        anchors.fill: parent
        color: "#000000"
        opacity: 0
        visible: opacity > 0.01
        z: 100

        Item {
            id: photoFrame
            anchors.horizontalCenter: parent.horizontalCenter
            y: 30
            width: 396
            height: 244

            Image {
                id: photoDisplay
                anchors.fill: parent
                anchors.margins: 4
                fillMode: Image.PreserveAspectFit
                source: ""
                cache: false
            }

            // 4 crisp amber viewfinder corner brackets
            Rectangle { x: 0; y: 0; width: 20; height: 3; color: root.colAmber }
            Rectangle { x: 0; y: 0; width: 3; height: 20; color: root.colAmber }
            Rectangle { x: parent.width - 20; y: 0; width: 20; height: 3; color: root.colAmber }
            Rectangle { x: parent.width - 3; y: 0; width: 3; height: 20; color: root.colAmber }
            Rectangle { x: 0; y: parent.height - 3; width: 20; height: 3; color: root.colAmber }
            Rectangle { x: 0; y: parent.height - 20; width: 3; height: 20; color: root.colAmber }
            Rectangle { x: parent.width - 20; y: parent.height - 3; width: 20; height: 3; color: root.colAmber }
            Rectangle { x: parent.width - 3; y: parent.height - 20; width: 3; height: 20; color: root.colAmber }
        }

        Text {
            anchors.top: photoFrame.bottom
            anchors.topMargin: 10
            anchors.horizontalCenter: parent.horizontalCenter
            text: "CAMERA CAPTURE"
            font.family: "Monospace"
            font.pixelSize: 14
            font.bold: true
            font.letterSpacing: 1.5
            color: root.colAmber
        }

        Rectangle {
            id: shutterFlash
            anchors.fill: parent
            color: "#FFFFFF"
            opacity: 0
            visible: opacity > 0.01
        }

        // Swallow touches while photo viewfinder overlay is visible
        MouseArea {
            anchors.fill: parent
            enabled: photoOverlay.opacity > 0.05
        }

        NumberAnimation {
            id: shutterFlashAnim
            target: shutterFlash
            property: "opacity"
            from: 0.72
            to: 0
            duration: 200
            easing.type: Easing.OutQuad
        }

        NumberAnimation {
            id: photoFadeIn
            target: photoOverlay
            property: "opacity"
            from: 0
            to: 0.98
            duration: 240
            easing.type: Easing.OutQuad
        }

        NumberAnimation {
            id: photoFadeOut
            target: photoOverlay
            property: "opacity"
            from: 0.98
            to: 0
            duration: 420
            easing.type: Easing.InOutQuad
        }

        Timer {
            id: photoHideTimer
            interval: 5000
            running: false
            repeat: false
            onTriggered: photoFadeOut.start()
        }
    }

    // ============================================================
    // ANDROID PAIRING OVERLAY (QR + 6-digit code + speech status)
    // ============================================================
    Rectangle {
        id: pairingOverlay
        anchors.fill: parent
        color: "#0E0D0A"
        visible: root.pairingActive
        z: 1100

        Rectangle {
            x: 0
            y: 0
            width: parent.width
            height: 3
            color: root.colAmber
        }

        // Swallow touches while pairing overlay covers the robot face
        MouseArea {
            anchors.fill: parent
            enabled: pairingOverlay.visible
        }

        Text {
            id: pairingTitle
            x: 24
            y: 16
            text: root.pairingState === "success" ? "PHONE PAIRED"
                : root.pairingState === "expired" ? "PAIRING TIMED OUT"
                : root.pairingState === "error" ? "PAIRING FAILED"
                : "PAIRING MODE"
            color: root.colAmber
            font.family: "Monospace"
            font.pixelSize: 20
            font.bold: true
            font.letterSpacing: 2
        }

        Text {
            anchors.right: parent.right
            anchors.rightMargin: 24
            y: 20
            text: root.pairingRobotName
            color: root.colHud
            font.family: "Monospace"
            font.pixelSize: 13
        }

        // QR code panel (active state only)
        Rectangle {
            id: pairingQrPanel
            x: 24
            y: 62
            width: 196
            height: 196
            radius: 12
            color: "#FFFFFF"
            visible: root.pairingState === "active"

            Image {
                id: pairingQrImage
                anchors.centerIn: parent
                width: 176
                height: 176
                source: root.pairingQrSource
                cache: false
                smooth: false
                fillMode: Image.PreserveAspectFit
            }
        }

        Column {
            x: root.pairingState === "active" ? 244 : 24
            y: root.pairingState === "active" ? 66 : 112
            width: root.pairingState === "active" ? 212 : 432
            spacing: 8

            Text {
                visible: root.pairingState === "active"
                text: "SCAN QR OR ENTER CODE"
                color: root.colHud
                font.family: "Monospace"
                font.pixelSize: 12
                font.bold: true
            }

            Text {
                visible: root.pairingState === "active"
                text: root.pairingCode
                color: root.colAmberBright
                font.family: "Monospace"
                font.pixelSize: 54
                font.bold: true
                font.letterSpacing: 5
            }

            Text {
                visible: root.pairingState === "active"
                text: {
                    var sc = root.pairingSafetyCode || ""
                    if (sc.length > 9 && sc.charAt(9) === "-") {
                        return "Verify fingerprint:\n" + sc.substring(0, 9) + "\n" + sc.substring(10)
                    }
                    return "Verify fingerprint: " + sc
                }
                color: root.colText
                font.family: "Monospace"
                font.pixelSize: 12
                lineHeight: 1.15
            }

            Text {
                visible: root.pairingState === "active"
                text: "Expires in " + root.pairingRemainingSeconds + " s"
                color: root.pairingRemainingSeconds <= 15 ? root.colAccent : root.colHud
                font.family: "Monospace"
                font.pixelSize: 13
            }

            Text {
                visible: root.pairingState === "active"
                text: "Waiting for your phone in the Shatrox app..."
                color: root.colTextMuted
                font.family: "Monospace"
                font.pixelSize: 11
                wrapMode: Text.Wrap
                width: parent.width
            }

            Text {
                visible: root.pairingState === "success"
                text: root.pairingMessage !== "" ? root.pairingMessage : "Your phone is now paired."
                color: root.colAmberBright
                font.family: "Monospace"
                font.pixelSize: 24
                font.bold: true
                wrapMode: Text.Wrap
                width: parent.width
            }

            Text {
                visible: root.pairingState === "success" && root.pairingPhoneName !== ""
                text: root.pairingPhoneName
                color: root.colText
                font.family: "Monospace"
                font.pixelSize: 16
            }

            Text {
                visible: root.pairingState === "expired" || root.pairingState === "error"
                text: root.pairingMessage !== "" ? root.pairingMessage
                    : (root.pairingState === "expired" ? "Pairing timed out. Start pairing again from the app."
                                                      : "Pairing failed. Start pairing again from the app.")
                color: root.colAccent
                font.family: "Monospace"
                font.pixelSize: 20
                wrapMode: Text.Wrap
                width: parent.width
            }
        }
    }

    // ============================================================
    // ORGANIC MOTION TIMERS (Low CPU, event-driven)
    // ============================================================

    // Gentle idle breathing
    SequentialAnimation {
        running: root.faceMode === "idle"
        loops: Animation.Infinite
        NumberAnimation { target: root; property: "breathOffset"; to: -3; duration: 1800; easing.type: Easing.InOutSine }
        NumberAnimation { target: root; property: "breathOffset"; to: 3; duration: 1800; easing.type: Easing.InOutSine }
    }

    // Voice visualizer tick (runs ONLY during active speech/listening/filler)
    Timer {
        interval: 90
        running: root.isTalkingAnimActive
        repeat: true
        onTriggered: root.waveTick = (root.waveTick + 1) % 1000
    }

    // Randomized natural saccades + state/motion-driven gaze
    Timer {
        id: gazeTimer
        interval: 1800
        running: true
        repeat: true
        property int searchDir: 1

        onTriggered: {
            if (root.faceMode === "obstacle") {
                root.updateMotionGaze()
                interval = 400
            } else if (root.faceMode === "moving") {
                if (root.motionAction === "exploring") {
                    searchDir = -searchDir
                    root.gazeX = searchDir * 32
                    root.gazeY = -2
                    interval = 1000
                } else if (root.motionAction === "moving_backward") {
                    searchDir = -searchDir
                    root.gazeX = searchDir * 26
                    root.gazeY = 6
                    interval = 500
                } else {
                    root.updateMotionGaze()
                    interval = 500
                }
            } else if (root.faceMode === "idle") {
                var r = Math.random()
                if (r < 0.35) {
                    root.gazeX = 0
                    root.gazeY = 0
                } else {
                    root.gazeX = (Math.random() - 0.5) * 54
                    root.gazeY = (Math.random() - 0.5) * 24
                }
                interval = 1400 + Math.random() * 2400
            } else if (root.faceMode === "searching") {
                searchDir = -searchDir
                root.gazeX = searchDir * 46
                root.gazeY = 2
                interval = 900
            } else if (root.faceMode === "thinking" || root.faceMode === "thinking_filler") {
                root.gazeX = 18 + (Math.random() - 0.5) * 14
                root.gazeY = -10
                interval = 1400
            } else if (root.faceMode === "listening") {
                root.gazeX = 0
                root.gazeY = -4
                interval = 800
            } else if (root.faceMode === "confused") {
                root.gazeX = 18
                root.gazeY = -8
                interval = 800
            } else {
                root.gazeX = 0
                root.gazeY = 0
                interval = 800
            }
        }
    }

    // Natural blinking with occasional organic double-blink
    Timer {
        id: blinkTimer
        interval: 2800 + Math.random() * 2600
        running: true
        repeat: true
        onTriggered: {
            if (root.faceMode !== "laugh" && root.faceMode !== "happy_speaking" &&
                root.faceMode !== "camera" && root.faceMode !== "shutdown" && root.faceMode !== "obstacle") {
                root.doubleBlinkPending = (Math.random() < 0.22)
                blinkAnimation.start()
            }
            interval = 2600 + Math.random() * 3000
        }
    }

    SequentialAnimation {
        id: blinkAnimation
        NumberAnimation { target: root; property: "blinkProgress"; to: 1.0; duration: 95; easing.type: Easing.InQuad }
        PauseAnimation { duration: 60 }
        NumberAnimation { target: root; property: "blinkProgress"; to: 0.0; duration: 110; easing.type: Easing.OutQuad }
        onStopped: {
            if (root.doubleBlinkPending && root.faceMode !== "laugh" && root.faceMode !== "shutdown") {
                root.doubleBlinkPending = false
                doubleBlinkDelay.start()
            }
        }
    }

    Timer {
        id: doubleBlinkDelay
        interval: 130
        running: false
        repeat: false
        onTriggered: blinkAnimation.start()
    }

    // ============================================================
    // IPC MONITORS
    // ============================================================

    // Channel 1: Structured robot state (/run/ai-robot/state.json)
    Timer {
        id: stateMonitor
        interval: 200
        running: true
        repeat: true

        property string stateFile: "/run/ai-robot/state.json"
        property string lastRaw: ""

        onTriggered: {
            var content = fileReader.readFile(stateFile)
            if (content !== "" && content !== lastRaw) {
                lastRaw = content
                try {
                    var parsed = JSON.parse(content)
                    if (!root.hasStateJson) {
                        root.hasStateJson = true
                        legacyQaMonitor.stop()
                    }
                    root.applyStateUpdate(
                        parsed.state || "wake_listening",
                        parsed.text || "",
                        parsed.question || "",
                        parsed.answer || "",
                        parsed.event || "",
                        parsed.event_ts || 0
                    )
                } catch (e) {
                    console.log("State JSON parse error:", e)
                }
            }
        }
    }

    // Channel 2: Motor motion & obstacle reflex state (/run/ai-robot/motion.json)
    Timer {
        id: motionMonitor
        interval: 150
        running: true
        repeat: true

        property string motionFile: "/run/ai-robot/motion.json"
        property string lastRaw: ""
        property bool initialized: false

        onTriggered: {
            var content = fileReader.readFile(motionFile)
            if (content !== "" && content !== lastRaw) {
                lastRaw = content
                try {
                    var parsed = JSON.parse(content)
                    var newAction = parsed.action || "stopped"
                    var newObstacle = parsed.obstacle || "none"
                    var prevObstacle = root.motionObstacle
                    root.motionAction = newAction
                    root.motionObstacle = newObstacle

                    if (newObstacle === "none") {
                        root.obstacleAlertActive = false
                        obstacleAlertTimer.stop()
                    } else if (newAction !== "stopped") {
                        root.obstacleAlertActive = true
                        obstacleAlertTimer.stop()
                    } else if (initialized && (prevObstacle === "none" || root.obstacleAlertActive)) {
                        // Brief startled glance when parked or transitioning from moving -> stopped at an obstacle
                        root.obstacleAlertActive = true
                        obstacleAlertTimer.restart()
                    }

                    initialized = true
                    root.updateMotionGaze()
                } catch (e) {
                    console.log("Motion JSON parse error:", e)
                }
            }
        }
    }

    // Legacy fallback monitor (/run/ai-robot/qa-display.txt) if state JSON is absent
    Timer {
        id: legacyQaMonitor
        interval: 500
        running: true
        repeat: true

        property string qaFile: "/run/ai-robot/qa-display.txt"
        property string lastContent: ""

        onTriggered: {
            if (root.hasStateJson) return
            var content = fileReader.readFile(qaFile)
            if (content === lastContent) return
            lastContent = content
            var trimmed = content.trim()
            if (trimmed === "") {
                root.applyStateUpdate("wake_listening", "", "", "", "", 0)
            } else if (trimmed.indexOf("LISTENING") !== -1) {
                root.applyStateUpdate("listening", "Listening...", "", "", "", 0)
            } else {
                var clean = trimmed.replace(/^[^\x20-\x7E]+\s*/gm, "")
                root.applyStateUpdate("speaking", clean, "", clean, "", 0)
            }
        }
    }

    // Touch monitor (ADS7846 IRQ workaround)
    Timer {
        id: touchMonitor
        interval: 100
        running: true
        repeat: true

        property string touchFile: "/run/ai-robot/touch-trigger"
        property string lastTouch: ""

        onTriggered: {
            var content = fileReader.readFile(touchFile)
            if (content !== "" && content !== lastTouch) {
                lastTouch = content
                console.log("TOUCH DETECTED via IRQ monitor!")
                root.triggerLaugh()
            }
        }
    }

    // Camera photo trigger monitor
    Timer {
        id: photoMonitor
        interval: 200
        running: true
        repeat: true

        property string triggerFile: "/run/ai-robot/photo-trigger"
        property string lastTrigger: ""
        property string photoFile: "/run/ai-robot/latest-photo.jpg"

        onTriggered: {
            var trigger = fileReader.readFile(triggerFile)
            if (trigger !== "" && trigger !== lastTrigger) {
                lastTrigger = trigger
                console.log("New photo detected - showing viewfinder overlay")
                photoFadeOut.stop()
                photoDisplay.source = ""
                photoDisplay.source = "file://" + photoFile
                photoFadeIn.restart()
                shutterFlashAnim.restart()
                photoHideTimer.restart()
            }
        }
    }

    // CPU temperature monitor (1 Hz)
    Timer {
        id: cpuTempMonitor
        interval: 1000
        running: true
        repeat: true

        property real temperature: 0.0
        property string tempColor: "#4ADE80"
        property string thermalFile: "/sys/class/thermal/thermal_zone0/temp"

        function updateColor() {
            if (temperature < 50) {
                tempColor = "#4ADE80"
            } else if (temperature < 60) {
                tempColor = "#F5B82E"
            } else if (temperature < 70) {
                tempColor = "#FF7A2F"
            } else {
                tempColor = "#EF4444"
            }
        }

        onTriggered: {
            var content = fileReader.readFile(thermalFile)
            if (content !== "") {
                var tempMilliC = parseInt(content.trim())
                if (!isNaN(tempMilliC)) {
                    temperature = tempMilliC / 1000.0
                    updateColor()
                }
            }
        }
    }

    // Speaker volume monitor (2 Hz)
    Timer {
        id: volumeMonitor
        interval: 500
        running: true
        repeat: true

        property real volumePercent: 0.0
        property bool initialized: false
        property string volumeColor: "#8E8472"
        property string volumeFile: "/run/ai-robot/volume-status"

        function updateColor() {
            if (volumePercent <= 85) {
                volumeColor = "#8E8472"
            } else if (volumePercent <= 95) {
                volumeColor = "#FF7A2F"
            } else {
                volumeColor = "#EF4444"
            }
        }

        onTriggered: {
            var content = fileReader.readFile(volumeFile)
            if (content !== "") {
                var percent = parseInt(content.trim())
                if (!isNaN(percent)) {
                    if (initialized && percent !== volumePercent) {
                        root.volHighlight = true
                        volHighlightTimer.restart()
                    }
                    volumePercent = percent
                    initialized = true
                    updateColor()
                }
            }
        }
    }

    // Android pairing overlay monitor (/run/ai-robot/pairing.json)
    Timer {
        id: pairingMonitor
        interval: 250
        running: true
        repeat: true

        property string pairingFile: "/run/ai-robot/pairing.json"
        property string pairingQrFile: "/run/ai-robot/pairing-qr.png"
        property string lastRaw: ""
        property string lastQrKey: ""

        onTriggered: {
            var content = fileReader.readFile(pairingFile)
            if (content === "") {
                lastRaw = ""
                lastQrKey = ""
                root.pairingActive = false
                root.pairingState = "idle"
                root.pairingQrSource = ""
                root.pairingRemainingSeconds = 0
                return
            }
            var nowSec = Date.now() / 1000
            if (content !== lastRaw) {
                lastRaw = content
                try {
                    var parsed = JSON.parse(content)
                    var state = parsed.state || "idle"
                    var exp = parsed.expires_at || 0
                    // Auto-dismiss orphaned pairing.json left by a crashed API process
                    if (state === "active" && exp > 0 && nowSec > exp + 10) {
                        root.pairingState = "idle"
                        root.pairingActive = false
                        root.pairingQrSource = ""
                        root.pairingRemainingSeconds = 0
                        lastQrKey = ""
                        return
                    }
                    root.pairingState = state
                    root.pairingActive = state !== "idle"
                    root.pairingRobotName = parsed.robot_name || "Shatrox"
                    root.pairingCode = parsed.code || ""
                    root.pairingSafetyCode = parsed.safety_code || ""
                    root.pairingPhoneName = parsed.phone_name || ""
                    root.pairingMessage = parsed.message || ""
                    root.pairingExpiresAt = exp
                    if (state === "active") {
                        var qrKey = state + "|" + (parsed.code || "") + "|" + (parsed.updated_at || "")
                        if (qrKey !== lastQrKey) {
                            lastQrKey = qrKey
                            // Force Qt Image to reload PNG from disk on consecutive pairing sessions
                            root.pairingQrSource = ""
                            pairingQrImage.source = ""
                            root.pairingQrSource = "file://" + pairingQrFile
                            pairingQrImage.source = root.pairingQrSource
                        }
                    } else {
                        lastQrKey = ""
                        root.pairingQrSource = ""
                    }
                } catch (e) {
                    lastQrKey = ""
                    root.pairingActive = false
                    root.pairingState = "idle"
                    root.pairingQrSource = ""
                    root.pairingRemainingSeconds = 0
                    return
                }
            }
            if (root.pairingState === "active" && root.pairingExpiresAt > 0) {
                if (nowSec > root.pairingExpiresAt + 10) {
                    root.pairingActive = false
                    root.pairingState = "idle"
                    root.pairingQrSource = ""
                    root.pairingRemainingSeconds = 0
                    lastQrKey = ""
                } else {
                    root.pairingRemainingSeconds = Math.max(0, Math.ceil(root.pairingExpiresAt - nowSec))
                }
            } else {
                root.pairingRemainingSeconds = 0
            }
        }
    }

    // Brand boot badge: Rox app icon on Obsidian background, then live face
    Timer {
        id: brandSplashTimer
        interval: 1500
        running: true
        repeat: false
        onTriggered: root.splashOpacity = 0.0
    }

    Rectangle {
        id: brandSplash
        anchors.fill: parent
        color: "#000000"
        opacity: root.splashOpacity
        visible: opacity > 0.01
        z: 1000

        Behavior on opacity {
            NumberAnimation { duration: 350; easing.type: Easing.OutCubic }
        }

        Image {
            anchors.centerIn: parent
            source: "file:///usr/share/shatrox/brand/shatrox-app-icon-512.png"
            sourceSize.width: 176
            sourceSize.height: 176
            width: 176
            height: 176
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
        }
    }

    // Synchronous local file reader (requires QML_XHR_ALLOW_FILE_READ=1)
    QtObject {
        id: fileReader

        function readFile(filePath) {
            var xhr = new XMLHttpRequest()
            xhr.open("GET", "file://" + filePath, false)
            try {
                xhr.send()
                if (xhr.status === 200 || xhr.status === 0) {
                    return xhr.responseText
                }
            } catch (e) {
                // Silent for optional transient IPC files
            }
            return ""
        }
    }

    Component.onCompleted: {
        // Apply the single root-level orientation transform to all visual layers.
        root.contentItem.rotation = root.displayRotation
        root.contentItem.transformOrigin = Item.Center
        console.log("Shatrox Tactile Amber Robot Face Started (displayRotation=" + root.displayRotation + " deg)")
        // Seed existing trigger timestamps so restarts do not replay stale events
        touchMonitor.lastTouch = fileReader.readFile(touchMonitor.touchFile)
        photoMonitor.lastTrigger = fileReader.readFile(photoMonitor.triggerFile)
        // Seed existing event_ts so restarts do not replay stale transient events
        var initState = fileReader.readFile(stateMonitor.stateFile)
        if (initState !== "") {
            try {
                var parsedInit = JSON.parse(initState)
                if (parsedInit.event_ts) root.lastEventTs = parsedInit.event_ts
            } catch (e) {}
        }
        cpuTempMonitor.triggered()
        volumeMonitor.triggered()
        stateMonitor.triggered()
        motionMonitor.triggered()
        pairingMonitor.triggered()
    }
}
