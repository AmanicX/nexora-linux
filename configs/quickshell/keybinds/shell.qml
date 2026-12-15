import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root

    // ------------------------------------------------------------ Live Shell Theme Sync
    FileView {
        id: themeFile
        path: Quickshell.env("HOME") + "/.config/quickshell/keybinds/theme.json"
        blockLoading: true
        watchChanges: true
        onFileChanged: reload()
    }

    FileView {
        id: noctaliaSettingsFile
        path: Quickshell.env("HOME") + "/.local/state/noctalia/settings.toml"
        watchChanges: true
        onFileChanged: themeSyncDebounce.restart()
    }

    Timer {
        id: themeSyncDebounce
        interval: 120
        onTriggered: root.syncTheme()
    }

    Process {
        id: themeSyncProc
        command: [
            "python3",
            Quickshell.env("HOME") + "/.config/quickshell/keybinds/theme_sync.py"
        ]
        onExited: function(code, status) {
            if (code === 0) {
                themeFile.reload();
            }
        }
    }

    function syncTheme() {
        if (!themeSyncProc.running) {
            themeSyncProc.running = true;
        }
    }

    Component.onCompleted: syncTheme()

    property var themeData: {
        try {
            var raw = themeFile.text();
            if (raw && raw.trim().length > 0) {
                return JSON.parse(raw);
            }
        } catch (e) {}
        return {};
    }

    function themeColor(key, fallback) {
        var val = themeData ? themeData[key] : null;
        return (typeof val === "string" && val.length >= 4) ? val : fallback;
    }

    function withAlpha(c, alpha) {
        var col = Qt.color(c);
        return Qt.rgba(col.r, col.g, col.b, alpha);
    }

    readonly property bool isLight: (themeData && themeData.mode === "light")
    readonly property string themeName: (themeData && themeData.theme_name) ? themeData.theme_name : "Nexora"

    // Reactive Palette Tokens (synced from active Nexora Shell theme)
    readonly property color surface: themeColor("surface", "#0b0e14")
    readonly property color surfaceElevated: themeColor("surface_elevated", "#11151d")
    readonly property color surfaceContainer: themeColor("surface_container", "#161b22")
    readonly property color surfaceContainerHigh: themeColor("surface_container_high", "#21262d")
    readonly property color hoverBg: themeColor("hover", "#21262d")
    readonly property color fg: themeColor("on_surface", "#f0f4f8")
    readonly property color muted: themeColor("on_surface_variant", "#8b949e")
    readonly property color faint: withAlpha(muted, isLight ? 0.85 : 0.78)
    readonly property color hairline: themeColor("outline_variant", "#30363d")
    readonly property color accent: themeColor("primary", "#58a6ff")
    readonly property color accentFg: themeColor("on_primary", "#0b0e14")
    readonly property color accentHover: themeColor("accent_hover", "#79b8ff")
    readonly property color accentSoft: themeColor("accent_soft", "#0f1e30")
    readonly property color secondary: themeColor("secondary", "#bc8cff")
    readonly property color keycapBg: themeColor("keycap_bg", "#21262d")
    readonly property color keycapBorder: themeColor("keycap_border", "#484f58")
    readonly property color keycapShadow: themeColor("keycap_shadow", "#010409")
    readonly property color warning: themeColor("warning", "#fbbf24")
    readonly property color errorColor: themeColor("error", "#f85149")
    readonly property color successColor: themeColor("success", "#3fb950")

    // ------------------------------------------------------------ State
    property bool opened: false
    property bool shown: false
    property bool mapped: false
    property string query: ""
    property string activeCategory: "All"
    property int selectedIndex: 1
    property var expandedGroups: ({})

    // Capture state
    property bool isCapturing: false
    property var editingItem: null
    property var heldMods: []
    property string capturedSpec: ""
    property string capturedDisplay: ""
    property string captureRevision: ""

    // Conflict modal state
    property bool showConflictModal: false
    property var conflictData: null

    // Toast state
    property string toastMessage: ""
    property string toastType: "info"
    property bool toastVisible: false

    function showToast(msg, type) {
        toastMessage = msg;
        toastType = type || "info";
        toastVisible = true;
        toastTimer.restart();
    }

    Timer {
        id: toastTimer
        interval: 3500
        onTriggered: root.toastVisible = false
    }

    // ------------------------------------------------------------ Data Source
    FileView {
        id: bindsFile
        path: Quickshell.env("HOME") + "/.config/quickshell/keybinds/keybinds.json"
        blockLoading: true
        watchChanges: true
        onFileChanged: reload()
    }

    property var keybindsData: {
        try {
            return JSON.parse(bindsFile.text());
        } catch (e) {
            return { total: 0, raw_total: 0, categories: [], groups: [] };
        }
    }

    property var categoryNames: {
        var names = ["All"];
        if (keybindsData && keybindsData.groups) {
            for (var i = 0; i < keybindsData.groups.length; i++) {
                names.push(keybindsData.groups[i].name);
            }
        }
        return names;
    }

    function categoryIcon(name) {
        var lower = (name || "").toLowerCase();
        if (lower === "all") return "\uf009";
        if (lower.indexOf("app") !== -1) return "\uf135";
        if (lower.indexOf("movement") !== -1 || lower.indexOf("sizing") !== -1) return "\uf0b2";
        if (lower.indexOf("window") !== -1) return "\uf2d0";
        if (lower.indexOf("nav") !== -1 || lower.indexOf("focus") !== -1) return "\uf14e";
        if (lower.indexOf("workspace") !== -1) return "\uf24d";
        if (lower.indexOf("monitor") !== -1 || lower.indexOf("display") !== -1) return "\uf108";
        if (lower.indexOf("media") !== -1 || lower.indexOf("audio") !== -1) return "\uf001";
        if (lower.indexOf("screen") !== -1 || lower.indexOf("shot") !== -1) return "\uf030";
        if (lower.indexOf("mouse") !== -1 || lower.indexOf("scroll") !== -1) return "\uf245";
        if (lower.indexOf("system") !== -1 || lower.indexOf("session") !== -1) return "\uf013";
        return "\uf11c";
    }

    function isModifierCap(cap) {
        var c = (cap || "").toLowerCase();
        return c === "super" || c === "mod" || c === "ctrl" || c === "control"
            || c === "alt" || c === "shift" || c === "meta" || c === "win";
    }

    // Per-category live match counts (respects active search query)
    property var categoryCounts: {
        var q = query.trim().toLowerCase();
        var counts = { "All": 0 };
        var gs = (keybindsData && keybindsData.groups) ? keybindsData.groups : [];
        var total = 0;
        for (var g = 0; g < gs.length; g++) {
            var grp = gs[g];
            var c = 0;
            for (var i = 0; i < grp.items.length; i++) {
                var it = grp.items[i];
                var hay = (it.search || (it.display + " " + it.title + " " + it.category)).toLowerCase();
                if (q === "" || hay.indexOf(q) !== -1) {
                    c++;
                }
            }
            counts[grp.name] = c;
            total += c;
        }
        counts["All"] = total;
        return counts;
    }

    function categoryCount(name) {
        return (categoryCounts && categoryCounts[name] !== undefined) ? categoryCounts[name] : 0;
    }

    // Flattened items list for navigation and search
    property var visibleItems: {
        var q = query.trim().toLowerCase();
        var cat = activeCategory;
        var out = [];
        var gs = (keybindsData && keybindsData.groups) ? keybindsData.groups : [];

        for (var g = 0; g < gs.length; g++) {
            var grp = gs[g];
            if (cat !== "All" && grp.name !== cat)
                continue;

            var matchingItems = [];
            for (var i = 0; i < grp.items.length; i++) {
                var it = grp.items[i];
                var hay = (it.search || (it.display + " " + it.title + " " + it.category)).toLowerCase();
                if (q !== "" && hay.indexOf(q) === -1)
                    continue;
                matchingItems.push(it);
            }

            if (matchingItems.length > 0) {
                out.push({
                    isHeader: true,
                    name: grp.name,
                    count: matchingItems.length
                });

                for (var j = 0; j < matchingItems.length; j++) {
                    var item = matchingItems[j];
                    out.push({
                        isHeader: false,
                        isGroup: item.is_group || false,
                        data: item
                    });

                    if (item.is_group && expandedGroups[item.id]) {
                        for (var k = 0; k < item.sub_items.length; k++) {
                            out.push({
                                isHeader: false,
                                isSubItem: true,
                                isGroup: false,
                                parentGroupId: item.id,
                                data: item.sub_items[k]
                            });
                        }
                    }
                }
            }
        }
        return out;
    }

    property var selectableIndices: {
        var indices = [];
        for (var i = 0; i < visibleItems.length; i++) {
            if (!visibleItems[i].isHeader)
                indices.push(i);
        }
        return indices;
    }

    function selectFirst() {
        selectedIndex = selectableIndices.length > 0 ? selectableIndices[0] : -1;
        shortcutsList.positionViewAtBeginning();
    }

    function cycleCategory(delta) {
        if (!categoryNames || categoryNames.length === 0) return;
        var idx = categoryNames.indexOf(activeCategory);
        if (idx === -1) idx = 0;
        var next = (idx + delta + categoryNames.length) % categoryNames.length;
        activeCategory = categoryNames[next];
        selectFirst();
    }

    function toggleGroupExpand(groupId) {
        var cur = !!expandedGroups[groupId];
        var nextMap = Object.assign({}, expandedGroups);
        nextMap[groupId] = !cur;
        expandedGroups = nextMap;
    }

    // ------------------------------------------------------------ Processes for Conflict & Apply
    function managerCommand(args) {
        var cmd = [
            "sh", "-c",
            "mgr=$(command -v nexora-keybinds-manager || command -v eva-keybinds-manager || echo /usr/local/bin/nexora-keybinds-manager); exec python3 \"$mgr\" \"$@\"",
            "--"
        ];
        for (var i = 0; i < args.length; i++) {
            cmd.push(String(args[i]));
        }
        return cmd;
    }

    Process {
        id: checkConflictProc
        command: []
        property var targetItem: null
        property string testSpec: ""
        property string testDisplay: ""
        property string revision: ""

        stdout: StdioCollector {
            id: conflictOut
        }

        onExited: function(code, status) {
            try {
                var res = JSON.parse(conflictOut.text);
                if (code !== 0 || res.error) {
                    root.showToast(res.message || "Failed to check shortcut conflicts", "error");
                    searchInput.forceActiveFocus();
                    return;
                }
                if (res.conflict) {
                    root.conflictData = {
                        targetItem: checkConflictProc.targetItem,
                        newSpec: checkConflictProc.testSpec,
                        newDisplay: checkConflictProc.testDisplay,
                        conflictingKey: res.conflicting_key,
                        conflictingTitle: res.conflicting_title,
                        conflictingLine: res.conflicting_line_no,
                        targetLine: checkConflictProc.targetItem.line_no,
                        revision: checkConflictProc.revision
                    };
                    root.showConflictModal = true;
                } else {
                    root.executeApply(checkConflictProc.targetItem.line_no, checkConflictProc.testSpec, "replace", null, checkConflictProc.revision);
                }
            } catch (e) {
                root.showToast("Failed to check shortcut conflicts", "error");
                searchInput.forceActiveFocus();
            }
        }
    }

    Process {
        id: applyEditProc
        command: []
        stdout: StdioCollector {
            id: applyOut
        }

        onExited: function(code, status) {
            try {
                var res = JSON.parse(applyOut.text);
                if (res.success) {
                    root.showToast(res.message || "Keybind updated successfully", "success");
                    bindsFile.reload();
                } else {
                    root.showToast(res.message || "Failed to update keybind", "error");
                }
            } catch (e) {
                root.showToast("Error processing configuration change", "error");
            }
        }
    }

    function checkAndApply(item, newSpec, newDisplay) {
        checkConflictProc.targetItem = item;
        checkConflictProc.testSpec = newSpec;
        checkConflictProc.testDisplay = newDisplay;
        checkConflictProc.revision = captureRevision;
        checkConflictProc.command = managerCommand([
            "--check-conflict", newSpec,
            "--target-line", String(item.line_no)
        ]);
        checkConflictProc.running = true;
    }

    function executeApply(targetLine, newSpec, mode, swapLine, revision) {
        if (!revision || applyEditProc.running) {
            root.showToast("Reopen the overlay before editing again", "error");
            searchInput.forceActiveFocus();
            return;
        }
        var args = [
            "--apply", String(targetLine), newSpec,
            "--mode", mode,
            "--expected-revision", revision
        ];
        if (mode === "swap" && swapLine) {
            args.push("--swap-line");
            args.push(String(swapLine));
        }
        applyEditProc.command = managerCommand(args);
        applyEditProc.running = true;
        searchInput.forceActiveFocus();
    }

    function cancelConflict() {
        showConflictModal = false;
        conflictData = null;
        searchInput.forceActiveFocus();
    }

    // ------------------------------------------------------------ Actions & Navigation
    function reset() {
        query = "";
        activeCategory = "All";
        selectedIndex = 1;
        searchInput.text = "";
        isCapturing = false;
        editingItem = null;
        showConflictModal = false;
        conflictData = null;
    }

    function show() {
        syncTheme();
        bindsFile.reload();
        reset();
        mapped = true;
        opened = true;
        Qt.callLater(function() {
            shown = true;
            searchInput.forceActiveFocus();
        });
    }

    function hide() {
        if (isCapturing) {
            cancelCapture();
            return;
        }
        shown = false;
        hideTimer.restart();
    }

    function toggle() {
        if (opened)
            hide();
        else
            show();
    }

    Timer {
        id: hideTimer
        interval: 190
        onTriggered: {
            root.mapped = false;
            root.opened = false;
        }
    }

    IpcHandler {
        target: "keybinds"
        function toggle(): void { root.toggle(); }
        function open(): void { root.show(); }
        function close(): void { root.hide(); }
    }

    // ------------------------------------------------------------ Key Capture Engine
    function startCapture(item) {
        if (!item || !item.editable || checkConflictProc.running || applyEditProc.running) return;
        captureRevision = keybindsData.revision || "";
        if (!captureRevision) {
            root.showToast("Reopen the overlay to refresh its shortcuts database", "error");
            return;
        }
        editingItem = item;
        heldMods = [];
        capturedSpec = "";
        capturedDisplay = "";
        isCapturing = true;
        captureFocusItem.forceActiveFocus();
    }

    function cancelCapture() {
        isCapturing = false;
        editingItem = null;
        heldMods = [];
        searchInput.forceActiveFocus();
    }

    function isModifierKey(key) {
        return key === Qt.Key_Control ||
               key === Qt.Key_Shift ||
               key === Qt.Key_Alt ||
               key === Qt.Key_Meta ||
               key === Qt.Key_Super_L ||
               key === Qt.Key_Super_R ||
               key === Qt.Key_AltGr;
    }

    function qtKeyToNiriKey(key, text) {
        if (key >= Qt.Key_A && key <= Qt.Key_Z) {
            return String.fromCharCode(key);
        }
        if (key >= Qt.Key_0 && key <= Qt.Key_9) {
            return String.fromCharCode(key);
        }
        if (key >= Qt.Key_F1 && key <= Qt.Key_F12) {
            return "F" + (key - Qt.Key_F1 + 1);
        }
        switch (key) {
            case Qt.Key_Return:
            case Qt.Key_Enter: return "Return";
            case Qt.Key_Space: return "Space";
            case Qt.Key_Tab: return "Tab";
            case Qt.Key_Escape: return "Escape";
            case Qt.Key_Backspace: return "BackSpace";
            case Qt.Key_Delete: return "Delete";
            case Qt.Key_Insert: return "Insert";
            case Qt.Key_Home: return "Home";
            case Qt.Key_End: return "End";
            case Qt.Key_PageUp: return "Page_Up";
            case Qt.Key_PageDown: return "Page_Down";
            case Qt.Key_Left: return "Left";
            case Qt.Key_Right: return "Right";
            case Qt.Key_Up: return "Up";
            case Qt.Key_Down: return "Down";
            case Qt.Key_Slash: return "Slash";
            case Qt.Key_Question: return "Slash";
            case Qt.Key_Backslash: return "backslash";
            case Qt.Key_BracketLeft: return "BracketLeft";
            case Qt.Key_BracketRight: return "BracketRight";
            case Qt.Key_Comma: return "Comma";
            case Qt.Key_Period: return "Period";
            case Qt.Key_Minus: return "Minus";
            case Qt.Key_Equal: return "Equal";
            case Qt.Key_Semicolon: return "semicolon";
            case Qt.Key_Apostrophe: return "apostrophe";
            case Qt.Key_QuoteDbl: return "quotedbl";
            case Qt.Key_QuoteLeft: return "grave";
            case Qt.Key_Print: return "Print";
            default:
                if (text && text.length === 1 && text.charCodeAt(0) >= 32 && text.charCodeAt(0) <= 126) {
                    return text.toUpperCase();
                }
                return "";
        }
    }

    function finishCapture(finalKey) {
        var mods = [];
        if (heldMods.indexOf("Super") !== -1) mods.push("Mod");
        if (heldMods.indexOf("Ctrl") !== -1) mods.push("Ctrl");
        if (heldMods.indexOf("Alt") !== -1) mods.push("Alt");
        if (heldMods.indexOf("Shift") !== -1) mods.push("Shift");

        var spec = mods.concat([finalKey]).join("+");
        var displayCaps = [];
        for (var i = 0; i < mods.length; i++) {
            displayCaps.push(mods[i] === "Mod" ? "Super" : mods[i]);
        }
        var keyDisplay = finalKey;
        if (finalKey === "Return") keyDisplay = "Enter";
        else if (finalKey === "Escape") keyDisplay = "Esc";
        else if (finalKey === "BackSpace") keyDisplay = "Backspace";
        else if (finalKey === "BracketLeft") keyDisplay = "[";
        else if (finalKey === "BracketRight") keyDisplay = "]";
        else if (finalKey === "Slash") keyDisplay = "/";
        displayCaps.push(keyDisplay);

        var displayStr = displayCaps.join(" + ");
        var target = editingItem;

        isCapturing = false;
        editingItem = null;
        heldMods = [];
        searchInput.forceActiveFocus();

        if (target) {
            checkAndApply(target, spec, displayStr);
        }
    }

    // ------------------------------------------------------------ Main Window
    PanelWindow {
        id: win
        visible: root.mapped
        screen: Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
        color: "transparent"
        focusable: root.opened
        exclusionMode: ExclusionMode.Ignore
        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.namespace: "keybinds"
        WlrLayershell.keyboardFocus: root.opened ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

        // Inhibit compositor shortcuts during live key capture
        ShortcutInhibitor {
            id: inhibitor
            window: win
            enabled: root.isCapturing
        }

        Item {
            id: captureFocusItem
            anchors.fill: parent
            focus: root.isCapturing

            Keys.onPressed: function(event) {
                if (!root.isCapturing) return;

                if (event.key === Qt.Key_Escape) {
                    root.cancelCapture();
                    event.accepted = true;
                    return;
                }

                var mods = [];
                if ((event.modifiers & Qt.MetaModifier) || event.key === Qt.Key_Super_L || event.key === Qt.Key_Super_R) {
                    if (mods.indexOf("Super") === -1) mods.push("Super");
                }
                if ((event.modifiers & Qt.ControlModifier) || event.key === Qt.Key_Control) {
                    if (mods.indexOf("Ctrl") === -1) mods.push("Ctrl");
                }
                if ((event.modifiers & Qt.AltModifier) || event.key === Qt.Key_Alt) {
                    if (mods.indexOf("Alt") === -1) mods.push("Alt");
                }
                if ((event.modifiers & Qt.ShiftModifier) || event.key === Qt.Key_Shift) {
                    if (mods.indexOf("Shift") === -1) mods.push("Shift");
                }
                root.heldMods = mods;

                if (root.isModifierKey(event.key)) {
                    event.accepted = true;
                    return;
                }

                var finalKey = root.qtKeyToNiriKey(event.key, event.text);
                if (finalKey !== "") {
                    root.finishCapture(finalKey);
                    event.accepted = true;
                }
            }

            Keys.onReleased: function(event) {
                if (!root.isCapturing) return;
                var mods = [];
                if (event.modifiers & Qt.MetaModifier) mods.push("Super");
                if (event.modifiers & Qt.ControlModifier) mods.push("Ctrl");
                if (event.modifiers & Qt.AltModifier) mods.push("Alt");
                if (event.modifiers & Qt.ShiftModifier) mods.push("Shift");
                root.heldMods = mods;
                event.accepted = true;
            }
        }

        // Subtle dimming scrim (lets Niri blur shine through cleanly)
        Rectangle {
            anchors.fill: parent
            color: root.isLight ? Qt.rgba(0, 0, 0, 0.22) : Qt.rgba(0, 0, 0, 0.42)
            opacity: root.shown ? 1 : 0
            Behavior on opacity {
                NumberAnimation { duration: 170; easing.type: Easing.OutCubic }
            }
            MouseArea {
                anchors.fill: parent
                onClicked: root.hide()
            }
        }

        // Main Glassmorphic Command-Palette Card
        Rectangle {
            id: mainCard
            anchors.centerIn: parent
            width: Math.min(parent.width - 48, 1120)
            height: Math.min(parent.height - 48, 760)
            radius: 20
            color: root.withAlpha(root.surface, root.isLight ? 0.94 : 0.90)
            border.width: 1
            border.color: root.withAlpha(root.accent, root.isLight ? 0.34 : 0.42)
            clip: true

            Behavior on color { ColorAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Behavior on border.color { ColorAnimation { duration: 220; easing.type: Easing.OutCubic } }

            opacity: root.shown ? 1 : 0
            scale: root.shown ? 1 : 0.965
            Behavior on opacity {
                NumberAnimation { duration: 190; easing.type: Easing.OutCubic }
            }
            Behavior on scale {
                NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
            }

            // Soft top ambient theme glow wash
            Rectangle {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                height: 110
                radius: 20
                gradient: Gradient {
                    GradientStop { position: 0.0; color: root.withAlpha(root.accent, root.isLight ? 0.10 : 0.11) }
                    GradientStop { position: 0.55; color: root.withAlpha(root.secondary, root.isLight ? 0.03 : 0.04) }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }

            // Subtle top specular rim line
            Rectangle {
                anchors.top: parent.top
                anchors.topMargin: 1
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width - 44
                height: 1
                color: root.withAlpha(root.fg, root.isLight ? 0.45 : 0.10)
            }

            MouseArea {
                anchors.fill: parent
                // absorb clicks inside card
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 22
                spacing: 16

                // ------------------------------------------------ Header
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 14

                    // Emblem Squircle
                    Rectangle {
                        Layout.preferredWidth: 42
                        Layout.preferredHeight: 42
                        radius: 13
                        color: root.withAlpha(root.accent, root.isLight ? 0.14 : 0.16)
                        border.width: 1
                        border.color: root.withAlpha(root.accent, root.isLight ? 0.32 : 0.38)
                        Behavior on color { ColorAnimation { duration: 200 } }
                        Behavior on border.color { ColorAnimation { duration: 200 } }

                        Text {
                            anchors.centerIn: parent
                            text: "\uf11c"
                            color: root.accent
                            font.family: "JetBrainsMono Nerd Font"
                            font.pixelSize: 18
                            Behavior on color { ColorAnimation { duration: 200 } }
                        }
                    }

                    ColumnLayout {
                        spacing: 2
                        Text {
                            text: "Keyboard Shortcuts"
                            color: root.fg
                            font.family: "Adwaita Sans"
                            font.pixelSize: 19
                            font.bold: true
                        }
                        Text {
                            text: "Search, filter, and live-rebind Niri shortcuts"
                            color: root.muted
                            font.family: "Adwaita Sans"
                            font.pixelSize: 12
                        }
                    }

                    Item { Layout.fillWidth: true }

                    // Live Synced Theme Pill
                    Rectangle {
                        radius: 14
                        color: root.withAlpha(root.surfaceContainer, root.isLight ? 0.90 : 0.82)
                        border.width: 1
                        border.color: root.withAlpha(root.hairline, 0.85)
                        implicitWidth: themeRow.implicitWidth + 20
                        implicitHeight: 28

                        Row {
                            id: themeRow
                            anchors.centerIn: parent
                            spacing: 7

                            Rectangle {
                                width: 8
                                height: 8
                                radius: 4
                                anchors.verticalCenter: parent.verticalCenter
                                color: root.accent
                                Behavior on color { ColorAnimation { duration: 200 } }
                            }

                            Text {
                                text: root.themeName
                                color: root.muted
                                font.family: "Adwaita Sans"
                                font.pixelSize: 11
                                font.bold: true
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                    }

                    // Total Binds Pill
                    Rectangle {
                        radius: 14
                        color: root.withAlpha(root.accent, root.isLight ? 0.12 : 0.14)
                        border.width: 1
                        border.color: root.withAlpha(root.accent, 0.32)
                        implicitWidth: totalLabel.implicitWidth + 20
                        implicitHeight: 28

                        Text {
                            id: totalLabel
                            anchors.centerIn: parent
                            text: (root.keybindsData.total || 0) + " binds"
                            color: root.accent
                            font.family: "JetBrainsMono Nerd Font"
                            font.pixelSize: 11
                            font.bold: true
                        }
                    }

                    // Close Button
                    Rectangle {
                        Layout.preferredWidth: 34
                        Layout.preferredHeight: 34
                        radius: 11
                        color: closeArea.containsMouse
                            ? root.withAlpha(root.errorColor, root.isLight ? 0.16 : 0.22)
                            : root.withAlpha(root.surfaceContainer, 0.82)
                        border.width: 1
                        border.color: closeArea.containsMouse
                            ? root.withAlpha(root.errorColor, 0.65)
                            : root.withAlpha(root.hairline, 0.85)
                        Behavior on color { ColorAnimation { duration: 120 } }
                        Behavior on border.color { ColorAnimation { duration: 120 } }

                        Text {
                            anchors.centerIn: parent
                            text: "\uf00d"
                            color: closeArea.containsMouse ? root.errorColor : root.muted
                            font.family: "JetBrainsMono Nerd Font"
                            font.pixelSize: 12
                            Behavior on color { ColorAnimation { duration: 120 } }
                        }

                        MouseArea {
                            id: closeArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.hide()
                        }
                    }
                }

                // ------------------------------------------------ Spotlight Search Bar
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 48
                    radius: 14
                    color: root.withAlpha(root.surfaceContainer, root.isLight ? 0.94 : 0.86)
                    border.width: searchInput.activeFocus ? 1.5 : 1
                    border.color: searchInput.activeFocus ? root.accent : root.withAlpha(root.hairline, 0.9)

                    Behavior on border.color {
                        ColorAnimation { duration: 150 }
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 16
                        anchors.rightMargin: 14
                        spacing: 12

                        Text {
                            text: "\uf002"
                            font.family: "JetBrainsMono Nerd Font"
                            font.pixelSize: 14
                            color: searchInput.activeFocus ? root.accent : root.muted
                            Behavior on color { ColorAnimation { duration: 150 } }
                        }

                        TextInput {
                            id: searchInput
                            Layout.fillWidth: true
                            Layout.preferredHeight: 28
                            verticalAlignment: TextInput.AlignVCenter
                            color: root.fg
                            selectionColor: root.withAlpha(root.accent, 0.35)
                            selectedTextColor: root.fg
                            font.family: "Adwaita Sans"
                            font.pixelSize: 14
                            clip: true

                            onTextChanged: {
                                root.query = text;
                                root.selectFirst();
                            }

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: searchInput.text === ""
                                text: "Filter by key, action, description, or category…"
                                color: root.muted
                                font.family: "Adwaita Sans"
                                font.pixelSize: 14
                            }

                            Keys.onPressed: function(event) {
                                if (event.key === Qt.Key_Down) {
                                    root.navigateSelection(1);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Up) {
                                    root.navigateSelection(-1);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_PageDown) {
                                    root.navigateSelection(6);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_PageUp) {
                                    root.navigateSelection(-6);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Tab) {
                                    root.cycleCategory(1);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Backtab) {
                                    root.cycleCategory(-1);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                    root.editSelected();
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Escape) {
                                    if (searchInput.text !== "") {
                                        searchInput.text = "";
                                    } else {
                                        root.hide();
                                    }
                                    event.accepted = true;
                                }
                            }
                        }

                        // Live Match Counter Pill while filtering
                        Rectangle {
                            visible: searchInput.text !== ""
                            radius: 10
                            color: root.withAlpha(root.accent, 0.16)
                            implicitWidth: matchCountText.implicitWidth + 14
                            implicitHeight: 22

                            Text {
                                id: matchCountText
                                anchors.centerIn: parent
                                text: root.selectableIndices.length + (root.selectableIndices.length === 1 ? " match" : " matches")
                                color: root.accent
                                font.family: "JetBrainsMono Nerd Font"
                                font.pixelSize: 10
                                font.bold: true
                            }
                        }

                        // Clear Search Button
                        Rectangle {
                            visible: searchInput.text !== ""
                            Layout.preferredWidth: 24
                            Layout.preferredHeight: 24
                            radius: 12
                            color: clearArea.containsMouse ? root.withAlpha(root.hoverBg, 0.95) : "transparent"

                            Text {
                                anchors.centerIn: parent
                                text: "\uf00d"
                                color: clearArea.containsMouse ? root.fg : root.muted
                                font.family: "JetBrainsMono Nerd Font"
                                font.pixelSize: 10
                            }

                            MouseArea {
                                id: clearArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    searchInput.text = "";
                                    searchInput.forceActiveFocus();
                                }
                            }
                        }

                        // ESC Keycap Hint
                        Rectangle {
                            radius: 6
                            color: root.keycapBg
                            border.width: 1
                            border.color: root.withAlpha(root.hairline, 0.9)
                            implicitWidth: escHint.implicitWidth + 12
                            implicitHeight: 22

                            Text {
                                id: escHint
                                anchors.centerIn: parent
                                text: "ESC"
                                color: root.muted
                                font.family: "JetBrainsMono Nerd Font"
                                font.pixelSize: 9
                                font.bold: true
                            }
                        }
                    }
                }

                // ------------------------------------------------ Two-Pane Body
                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 16

                    // Left Category Sidebar Rail
                    Rectangle {
                        Layout.preferredWidth: 226
                        Layout.fillHeight: true
                        radius: 14
                        color: root.withAlpha(root.surfaceContainer, root.isLight ? 0.65 : 0.50)
                        border.width: 1
                        border.color: root.withAlpha(root.hairline, 0.55)
                        clip: true

                        ListView {
                            id: categoryList
                            anchors.fill: parent
                            anchors.margins: 8
                            model: root.categoryNames
                            spacing: 4
                            boundsBehavior: Flickable.StopAtBounds
                            clip: true

                            delegate: Rectangle {
                                property bool active: root.activeCategory === modelData
                                property bool hovered: catMouse.containsMouse
                                property int count: root.categoryCount(modelData)
                                width: categoryList.width
                                height: 36
                                radius: 10
                                color: active
                                    ? root.withAlpha(root.accent, root.isLight ? 0.14 : 0.18)
                                    : (hovered ? root.withAlpha(root.hoverBg, 0.72) : "transparent")

                                Behavior on color { ColorAnimation { duration: 120 } }

                                // Left active accent pill
                                Rectangle {
                                    visible: parent.active
                                    width: 3
                                    height: 18
                                    radius: 2
                                    anchors.left: parent.left
                                    anchors.leftMargin: 4
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: root.accent
                                }

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 13
                                    anchors.rightMargin: 10
                                    spacing: 10

                                    Text {
                                        text: root.categoryIcon(modelData)
                                        color: active ? root.accent : (hovered ? root.fg : root.muted)
                                        font.family: "JetBrainsMono Nerd Font"
                                        font.pixelSize: 12
                                        Layout.preferredWidth: 16
                                        horizontalAlignment: Text.AlignHCenter
                                        Behavior on color { ColorAnimation { duration: 120 } }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData
                                        color: active ? root.fg : (hovered ? root.fg : root.muted)
                                        font.family: "Adwaita Sans"
                                        font.pixelSize: 12
                                        font.bold: active
                                        elide: Text.ElideRight
                                        opacity: (count === 0 && root.query.trim() !== "") ? 0.45 : 1.0
                                    }

                                    Rectangle {
                                        radius: 8
                                        color: active
                                            ? root.withAlpha(root.accent, root.isLight ? 0.20 : 0.24)
                                            : root.withAlpha(root.surfaceElevated, 0.75)
                                        implicitWidth: Math.max(22, catCountLabel.implicitWidth + 10)
                                        implicitHeight: 19

                                        Text {
                                            id: catCountLabel
                                            anchors.centerIn: parent
                                            text: String(count)
                                            color: active ? root.accent : root.faint
                                            font.family: "JetBrainsMono Nerd Font"
                                            font.pixelSize: 10
                                            font.bold: active
                                        }
                                    }
                                }

                                MouseArea {
                                    id: catMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root.activeCategory = modelData;
                                        root.selectFirst();
                                        searchInput.forceActiveFocus();
                                    }
                                }
                            }
                        }
                    }

                    // Right Shortcuts Canvas
                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true

                        ListView {
                            id: shortcutsList
                            anchors.fill: parent
                            model: root.visibleItems
                            spacing: 5
                            boundsBehavior: Flickable.StopAtBounds
                            clip: true

                            ScrollBar.vertical: ScrollBar {
                                id: vScrollBar
                                active: true
                                policy: ScrollBar.AsNeeded
                                width: 6
                                contentItem: Rectangle {
                                    implicitWidth: 5
                                    radius: 3
                                    color: vScrollBar.pressed || vScrollBar.hovered
                                        ? root.withAlpha(root.accent, 0.75)
                                        : root.withAlpha(root.hairline, 0.65)
                                    Behavior on color { ColorAnimation { duration: 120 } }
                                }
                                background: Item {}
                            }

                            delegate: Item {
                                width: shortcutsList.width - 12
                                height: modelData.isHeader ? 34 : (modelData.isSubItem ? 46 : 54)

                                // Section Header
                                Item {
                                    visible: modelData.isHeader
                                    anchors.fill: parent

                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 6
                                        anchors.rightMargin: 6
                                        anchors.topMargin: index === 0 ? 0 : 6
                                        spacing: 8

                                        Text {
                                            text: modelData.isHeader ? root.categoryIcon(modelData.name) : ""
                                            color: root.accent
                                            font.family: "JetBrainsMono Nerd Font"
                                            font.pixelSize: 11
                                        }

                                        Text {
                                            text: modelData.isHeader ? modelData.name.toUpperCase() : ""
                                            color: root.accent
                                            font.family: "Adwaita Sans"
                                            font.pixelSize: 11
                                            font.bold: true
                                            font.letterSpacing: 1.4
                                        }

                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: 1
                                            gradient: Gradient {
                                                orientation: Gradient.Horizontal
                                                GradientStop { position: 0.0; color: root.withAlpha(root.accent, 0.28) }
                                                GradientStop { position: 0.7; color: root.withAlpha(root.hairline, 0.45) }
                                                GradientStop { position: 1.0; color: "transparent" }
                                            }
                                        }

                                        Text {
                                            text: modelData.isHeader ? (modelData.count + (modelData.count === 1 ? " item" : " items")) : ""
                                            color: root.faint
                                            font.family: "JetBrainsMono Nerd Font"
                                            font.pixelSize: 10
                                        }
                                    }
                                }

                                // Shortcut Row
                                Rectangle {
                                    id: rowCard
                                    visible: !modelData.isHeader
                                    anchors.fill: parent
                                    anchors.leftMargin: modelData.isSubItem ? 24 : 0
                                    radius: 12
                                    property bool isSelected: root.selectedIndex === index
                                    property bool isHovered: itemMouse.containsMouse

                                    color: isSelected
                                        ? root.withAlpha(root.accent, root.isLight ? 0.12 : 0.15)
                                        : (isHovered
                                            ? root.withAlpha(root.hoverBg, root.isLight ? 0.85 : 0.76)
                                            : root.withAlpha(root.surfaceContainer, modelData.isSubItem ? 0.34 : 0.48))
                                    border.width: 1
                                    border.color: isSelected
                                        ? root.withAlpha(root.accent, 0.55)
                                        : (isHovered ? root.withAlpha(root.hairline, 0.8) : "transparent")

                                    Behavior on color { ColorAnimation { duration: 110 } }
                                    Behavior on border.color { ColorAnimation { duration: 110 } }

                                    // Left selection accent bar
                                    Rectangle {
                                        visible: parent.isSelected
                                        width: 3
                                        height: parent.height - 20
                                        radius: 2
                                        anchors.left: parent.left
                                        anchors.leftMargin: 4
                                        anchors.verticalCenter: parent.verticalCenter
                                        color: root.accent
                                    }

                                    MouseArea {
                                        id: itemMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            root.selectedIndex = index;
                                            if (modelData.isGroup && modelData.data) {
                                                root.toggleGroupExpand(modelData.data.id);
                                            } else if (modelData.data && modelData.data.editable) {
                                                root.startCapture(modelData.data);
                                            }
                                        }
                                    }

                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 14
                                        anchors.rightMargin: 12
                                        spacing: 14

                                        // Tactile Mechanical Keycaps Column
                                        Row {
                                            spacing: 5
                                            Layout.preferredWidth: 238
                                            Layout.alignment: Qt.AlignVCenter

                                            Repeater {
                                                id: keycapRepeater
                                                model: modelData.isHeader ? [] : (modelData.data ? modelData.data.caps : [])

                                                Row {
                                                    id: capPair
                                                    spacing: 5
                                                    property bool isMod: root.isModifierCap(modelData)

                                                    // 3D beveled keycap (shadow base + lifted key face)
                                                    Item {
                                                        implicitWidth: capLabel.implicitWidth + 16
                                                        implicitHeight: 28

                                                        // Bottom mechanical bevel lip
                                                        Rectangle {
                                                            anchors.fill: parent
                                                            anchors.topMargin: 2
                                                            radius: 7
                                                            color: capPair.isMod
                                                                ? root.withAlpha(root.accent, root.isLight ? 0.30 : 0.38)
                                                                : root.keycapShadow
                                                        }

                                                        // Keycap top surface
                                                        Rectangle {
                                                            anchors.fill: parent
                                                            anchors.bottomMargin: 2
                                                            radius: 7
                                                            color: capPair.isMod
                                                                ? root.withAlpha(root.accent, root.isLight ? 0.14 : 0.18)
                                                                : root.keycapBg
                                                            border.width: 1
                                                            border.color: capPair.isMod
                                                                ? root.withAlpha(root.accent, 0.48)
                                                                : root.keycapBorder

                                                            Text {
                                                                id: capLabel
                                                                anchors.centerIn: parent
                                                                text: modelData
                                                                color: capPair.isMod ? root.accent : root.fg
                                                                font.family: "JetBrainsMono Nerd Font"
                                                                font.pixelSize: 11
                                                                font.bold: true
                                                            }
                                                        }
                                                    }

                                                    Text {
                                                        visible: index < (keycapRepeater.count - 1)
                                                        text: "+"
                                                        color: root.faint
                                                        font.family: "JetBrainsMono Nerd Font"
                                                        font.pixelSize: 10
                                                        anchors.verticalCenter: parent.verticalCenter
                                                    }
                                                }
                                            }
                                        }

                                        // Title & Command Stack
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            Layout.alignment: Qt.AlignVCenter
                                            spacing: 2

                                            Text {
                                                Layout.fillWidth: true
                                                text: modelData.isHeader ? "" : (modelData.data ? modelData.data.title : "")
                                                color: root.fg
                                                font.family: "Adwaita Sans"
                                                font.pixelSize: 13
                                                font.bold: true
                                                elide: Text.ElideRight
                                            }

                                            Text {
                                                Layout.fillWidth: true
                                                text: modelData.isHeader ? "" : (modelData.data ? modelData.data.action : "")
                                                color: root.muted
                                                font.family: "JetBrainsMono Nerd Font"
                                                font.pixelSize: 10
                                                elide: Text.ElideRight
                                            }
                                        }

                                        // Expandable Group Chip
                                        Rectangle {
                                            visible: !!modelData.isGroup
                                            radius: 9
                                            color: expandArea.containsMouse
                                                ? root.withAlpha(root.accent, root.isLight ? 0.22 : 0.26)
                                                : root.withAlpha(root.accent, root.isLight ? 0.11 : 0.14)
                                            border.width: 1
                                            border.color: root.withAlpha(root.accent, 0.35)
                                            implicitWidth: expandRow.implicitWidth + 16
                                            implicitHeight: 26
                                            Behavior on color { ColorAnimation { duration: 120 } }

                                            Row {
                                                id: expandRow
                                                anchors.centerIn: parent
                                                spacing: 6

                                                Text {
                                                    text: (modelData.data && root.expandedGroups[modelData.data.id]) ? "\uf077" : "\uf078"
                                                    color: root.accent
                                                    font.family: "JetBrainsMono Nerd Font"
                                                    font.pixelSize: 9
                                                    anchors.verticalCenter: parent.verticalCenter
                                                }

                                                Text {
                                                    text: (modelData.data && root.expandedGroups[modelData.data.id])
                                                        ? "Collapse"
                                                        : ((modelData.data && modelData.data.sub_items ? modelData.data.sub_items.length : 0) + " binds")
                                                    color: root.accent
                                                    font.family: "Adwaita Sans"
                                                    font.pixelSize: 11
                                                    font.bold: true
                                                    anchors.verticalCenter: parent.verticalCenter
                                                }
                                            }

                                            MouseArea {
                                                id: expandArea
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    if (modelData.data) {
                                                        root.toggleGroupExpand(modelData.data.id);
                                                    }
                                                }
                                            }
                                        }

                                        // Edit Button Pill
                                        Rectangle {
                                            visible: !modelData.isHeader && (modelData.data ? modelData.data.editable : false) && !modelData.isGroup
                                            radius: 9
                                            opacity: (rowCard.isHovered || rowCard.isSelected || editArea.containsMouse) ? 1.0 : 0.55
                                            color: editArea.containsMouse
                                                ? root.accent
                                                : root.withAlpha(root.surfaceContainerHigh, 0.85)
                                            border.width: 1
                                            border.color: editArea.containsMouse
                                                ? root.accent
                                                : root.withAlpha(root.hairline, 0.85)
                                            implicitWidth: editRow.implicitWidth + 16
                                            implicitHeight: 26
                                            Behavior on color { ColorAnimation { duration: 120 } }
                                            Behavior on opacity { NumberAnimation { duration: 120 } }

                                            Row {
                                                id: editRow
                                                anchors.centerIn: parent
                                                spacing: 5

                                                Text {
                                                    text: "\uf040"
                                                    color: editArea.containsMouse ? root.accentFg : root.muted
                                                    font.family: "JetBrainsMono Nerd Font"
                                                    font.pixelSize: 10
                                                    anchors.verticalCenter: parent.verticalCenter
                                                }

                                                Text {
                                                    text: "Edit"
                                                    color: editArea.containsMouse ? root.accentFg : root.fg
                                                    font.family: "Adwaita Sans"
                                                    font.pixelSize: 11
                                                    font.bold: true
                                                    anchors.verticalCenter: parent.verticalCenter
                                                }
                                            }

                                            MouseArea {
                                                id: editArea
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    if (modelData.data)
                                                        root.startCapture(modelData.data);
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Empty Search State
                        Column {
                            anchors.centerIn: parent
                            spacing: 10
                            visible: root.visibleItems.length === 0

                            Rectangle {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: 52
                                height: 52
                                radius: 16
                                color: root.withAlpha(root.accent, 0.14)
                                border.width: 1
                                border.color: root.withAlpha(root.accent, 0.35)

                                Text {
                                    anchors.centerIn: parent
                                    text: "\uf002"
                                    color: root.accent
                                    font.family: "JetBrainsMono Nerd Font"
                                    font.pixelSize: 20
                                }
                            }

                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: "No shortcuts found"
                                color: root.fg
                                font.family: "Adwaita Sans"
                                font.pixelSize: 15
                                font.bold: true
                            }

                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: "Nothing matches \"" + root.query + "\" in " + root.activeCategory + "."
                                color: root.muted
                                font.family: "Adwaita Sans"
                                font.pixelSize: 12
                            }

                            Rectangle {
                                anchors.horizontalCenter: parent.horizontalCenter
                                visible: root.query !== "" || root.activeCategory !== "All"
                                radius: 10
                                implicitWidth: resetBtnText.implicitWidth + 24
                                implicitHeight: 32
                                color: resetBtnArea.containsMouse ? root.accentHover : root.accent

                                Text {
                                    id: resetBtnText
                                    anchors.centerIn: parent
                                    text: "Clear filter"
                                    color: root.accentFg
                                    font.family: "Adwaita Sans"
                                    font.pixelSize: 12
                                    font.bold: true
                                }

                                MouseArea {
                                    id: resetBtnArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        searchInput.text = "";
                                        root.activeCategory = "All";
                                        root.selectFirst();
                                        searchInput.forceActiveFocus();
                                    }
                                }
                            }
                        }
                    }
                }

                // ------------------------------------------------ Footer Hint Bar
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: root.withAlpha(root.hairline, 0.55)
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 24
                    spacing: 12

                    Row {
                        spacing: 7
                        Rectangle {
                            width: 6
                            height: 6
                            radius: 3
                            anchors.verticalCenter: parent.verticalCenter
                            color: root.accent
                        }
                        Text {
                            text: "Click any shortcut or press Enter to rebind"
                            color: root.muted
                            font.family: "Adwaita Sans"
                            font.pixelSize: 11
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    Item { Layout.fillWidth: true }

                    Row {
                        spacing: 14

                        Repeater {
                            model: [
                                { key: "↑↓", label: "Navigate" },
                                { key: "Tab", label: "Category" },
                                { key: "Enter", label: "Edit" },
                                { key: "Esc", label: "Close" }
                            ]

                            Row {
                                spacing: 5
                                Rectangle {
                                    radius: 5
                                    color: root.keycapBg
                                    border.width: 1
                                    border.color: root.withAlpha(root.hairline, 0.9)
                                    implicitWidth: hintKey.implicitWidth + 10
                                    implicitHeight: 20
                                    anchors.verticalCenter: parent.verticalCenter

                                    Text {
                                        id: hintKey
                                        anchors.centerIn: parent
                                        text: modelData.key
                                        color: root.fg
                                        font.family: "JetBrainsMono Nerd Font"
                                        font.pixelSize: 9
                                        font.bold: true
                                    }
                                }
                                Text {
                                    text: modelData.label
                                    color: root.faint
                                    font.family: "Adwaita Sans"
                                    font.pixelSize: 11
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                        }
                    }
                }
            }

            // ------------------------------------------------ Key Capture Floating Modal
            Rectangle {
                id: captureOverlay
                visible: root.isCapturing
                anchors.fill: parent
                radius: 20
                color: root.isLight ? Qt.rgba(0, 0, 0, 0.28) : Qt.rgba(0, 0, 0, 0.64)

                MouseArea {
                    anchors.fill: parent
                    onClicked: root.cancelCapture()
                }

                Rectangle {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 64, 540)
                    implicitHeight: captureCol.implicitHeight + 56
                    radius: 18
                    color: root.surface
                    border.width: 1
                    border.color: root.withAlpha(root.accent, 0.65)

                    MouseArea { anchors.fill: parent }

                    Rectangle {
                        anchors.top: parent.top
                        anchors.left: parent.left
                        anchors.right: parent.right
                        height: 70
                        radius: 18
                        gradient: Gradient {
                            GradientStop { position: 0.0; color: root.withAlpha(root.accent, root.isLight ? 0.14 : 0.14) }
                            GradientStop { position: 1.0; color: "transparent" }
                        }
                    }

                    ColumnLayout {
                        id: captureCol
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.margins: 28
                        spacing: 18

                        // Pulsing Recording Badge
                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            radius: 14
                            color: root.withAlpha(root.accent, 0.14)
                            border.width: 1
                            border.color: root.withAlpha(root.accent, 0.42)
                            implicitWidth: recRow.implicitWidth + 24
                            implicitHeight: 28

                            Row {
                                id: recRow
                                anchors.centerIn: parent
                                spacing: 8

                                Item {
                                    width: 12
                                    height: 12
                                    anchors.verticalCenter: parent.verticalCenter

                                    Rectangle {
                                        anchors.centerIn: parent
                                        width: 12
                                        height: 12
                                        radius: 6
                                        color: root.withAlpha(root.accent, 0.35)
                                        SequentialAnimation on scale {
                                            loops: Animation.Infinite
                                            running: root.isCapturing
                                            NumberAnimation { to: 1.5; duration: 650; easing.type: Easing.InOutQuad }
                                            NumberAnimation { to: 1.0; duration: 650; easing.type: Easing.InOutQuad }
                                        }
                                    }

                                    Rectangle {
                                        anchors.centerIn: parent
                                        width: 7
                                        height: 7
                                        radius: 4
                                        color: root.accent
                                    }
                                }

                                Text {
                                    text: "LISTENING FOR SHORTCUT"
                                    color: root.accent
                                    font.family: "Adwaita Sans"
                                    font.pixelSize: 11
                                    font.bold: true
                                    font.letterSpacing: 1.3
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4

                            Text {
                                Layout.fillWidth: true
                                text: root.editingItem ? root.editingItem.title : ""
                                color: root.fg
                                font.family: "Adwaita Sans"
                                font.pixelSize: 19
                                font.bold: true
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.Wrap
                            }

                            Text {
                                Layout.fillWidth: true
                                text: root.editingItem ? ("Current: " + root.editingItem.display) : ""
                                color: root.muted
                                font.family: "JetBrainsMono Nerd Font"
                                font.pixelSize: 12
                                horizontalAlignment: Text.AlignHCenter
                            }
                        }

                        // Live Keycap Stage
                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.preferredWidth: Math.max(320, keycapRow.implicitWidth + 44)
                            Layout.preferredHeight: 74
                            radius: 14
                            color: root.surfaceContainer
                            border.width: 1.5
                            border.color: root.withAlpha(root.accent, 0.65)

                            Row {
                                id: keycapRow
                                anchors.centerIn: parent
                                spacing: 8

                                Repeater {
                                    model: root.heldMods

                                    Row {
                                        spacing: 8

                                        Item {
                                            implicitWidth: modLabel.implicitWidth + 24
                                            implicitHeight: 40

                                            Rectangle {
                                                anchors.fill: parent
                                                anchors.topMargin: 2
                                                radius: 9
                                                color: root.withAlpha(root.accent, 0.42)
                                            }
                                            Rectangle {
                                                anchors.fill: parent
                                                anchors.bottomMargin: 2
                                                radius: 9
                                                color: root.withAlpha(root.accent, 0.22)
                                                border.width: 1
                                                border.color: root.accent

                                                Text {
                                                    id: modLabel
                                                    anchors.centerIn: parent
                                                    text: modelData
                                                    color: root.accent
                                                    font.family: "JetBrainsMono Nerd Font"
                                                    font.pixelSize: 14
                                                    font.bold: true
                                                }
                                            }
                                        }

                                        Text {
                                            text: "+"
                                            color: root.muted
                                            font.family: "JetBrainsMono Nerd Font"
                                            font.pixelSize: 14
                                            anchors.verticalCenter: parent.verticalCenter
                                        }
                                    }
                                }

                                Item {
                                    implicitWidth: keyPrompt.implicitWidth + 24
                                    implicitHeight: 40

                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.topMargin: 2
                                        radius: 9
                                        color: root.keycapShadow
                                    }
                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.bottomMargin: 2
                                        radius: 9
                                        color: root.keycapBg
                                        border.width: 1
                                        border.color: root.keycapBorder

                                        Text {
                                            id: keyPrompt
                                            anchors.centerIn: parent
                                            text: "Press key…"
                                            color: root.muted
                                            font.family: "JetBrainsMono Nerd Font"
                                            font.pixelSize: 13
                                        }
                                    }
                                }
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: "Hold modifiers (Super, Ctrl, Alt, Shift) then press any key.\nCompositor shortcuts are safely inhibited while listening."
                            color: root.muted
                            font.family: "Adwaita Sans"
                            font.pixelSize: 12
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.Wrap
                        }

                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.preferredWidth: 132
                            Layout.preferredHeight: 36
                            radius: 10
                            color: cancelArea.containsMouse ? root.hoverBg : root.surfaceContainer
                            border.width: 1
                            border.color: root.hairline
                            Behavior on color { ColorAnimation { duration: 120 } }

                            Text {
                                anchors.centerIn: parent
                                text: "Cancel (Esc)"
                                color: root.fg
                                font.family: "Adwaita Sans"
                                font.pixelSize: 12
                                font.bold: true
                            }

                            MouseArea {
                                id: cancelArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.cancelCapture()
                            }
                        }
                    }
                }
            }

            // ------------------------------------------------ Conflict Resolution Modal
            ConflictDialog {
                id: conflictModal
                visible: root.showConflictModal
                anchors.fill: parent
                conflict: root.conflictData
                accent: root.accent
                accentFg: root.accentFg
                surface: root.surface
                surfaceContainer: root.surfaceContainer
                hoverBg: root.hoverBg
                fg: root.fg
                muted: root.muted
                hairline: root.hairline
                warningColor: root.warning
                isLight: root.isLight
                onCanceled: root.cancelConflict()
                onResolved: function(mode) {
                    var data = root.conflictData;
                    root.cancelConflict();
                    if (data)
                        root.executeApply(data.targetLine, data.newSpec, mode, data.conflictingLine, data.revision);
                }
            }

            // ------------------------------------------------ Floating Toast Banner
            Rectangle {
                anchors.bottom: parent.bottom
                anchors.bottomMargin: root.toastVisible ? 22 : 10
                anchors.horizontalCenter: parent.horizontalCenter
                implicitWidth: toastRow.implicitWidth + 30
                implicitHeight: 38
                radius: 19
                color: root.surfaceContainer
                border.width: 1.5
                border.color: root.toastType === "success"
                    ? root.successColor
                    : (root.toastType === "error" ? root.errorColor : root.accent)
                visible: root.toastVisible
                opacity: root.toastVisible ? 1 : 0

                Behavior on opacity { NumberAnimation { duration: 160 } }
                Behavior on anchors.bottomMargin { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

                Row {
                    id: toastRow
                    anchors.centerIn: parent
                    spacing: 9

                    Text {
                        text: root.toastType === "success" ? "\uf00c" : (root.toastType === "error" ? "\uf00d" : "\uf05a")
                        color: root.toastType === "success"
                            ? root.successColor
                            : (root.toastType === "error" ? root.errorColor : root.accent)
                        font.family: "JetBrainsMono Nerd Font"
                        font.pixelSize: 12
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Text {
                        text: root.toastMessage
                        color: root.fg
                        font.family: "Adwaita Sans"
                        font.pixelSize: 12
                        font.bold: true
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }

    function navigateSelection(delta) {
        if (visibleItems.length === 0) return;
        var newIdx = selectedIndex + delta;
        while (newIdx >= 0 && newIdx < visibleItems.length && visibleItems[newIdx].isHeader) {
            newIdx += (delta > 0 ? 1 : -1);
        }
        if (newIdx >= 0 && newIdx < visibleItems.length) {
            selectedIndex = newIdx;
            shortcutsList.positionViewAtIndex(newIdx, ListView.Contain);
        }
    }

    function editSelected() {
        if (selectedIndex >= 0 && selectedIndex < visibleItems.length) {
            var item = visibleItems[selectedIndex];
            if (item && !item.isHeader) {
                if (item.isGroup && item.data) {
                    toggleGroupExpand(item.data.id);
                } else if (item.data && item.data.editable) {
                    startCapture(item.data);
                }
            }
        }
    }
}
