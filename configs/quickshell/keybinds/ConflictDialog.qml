import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

FocusScope {
    id: dialog
    property var conflict: null
    property color accent: "#58a6ff"
    property color accentFg: "#0b0e14"
    property color surface: "#0d1117"
    property color surfaceContainer: "#161b22"
    property color hoverBg: "#21262d"
    property color fg: "#f4f4f5"
    property color muted: "#8b949e"
    property color hairline: "#30363d"
    property color warningColor: "#fbbf24"
    property bool isLight: false
    signal resolved(string mode)
    signal canceled()

    function withAlpha(col, a) {
        return Qt.rgba(col.r, col.g, col.b, a);
    }

    onVisibleChanged: {
        if (visible)
            Qt.callLater(function() { cancelButton.forceActiveFocus(); });
    }
    Keys.onEscapePressed: function(event) {
        canceled();
        event.accepted = true;
    }

    // Frosted scrim over parent card
    Rectangle {
        anchors.fill: parent
        radius: 20
        color: dialog.isLight ? Qt.rgba(0, 0, 0, 0.28) : Qt.rgba(0, 0, 0, 0.64)

        MouseArea {
            anchors.fill: parent
            onClicked: dialog.canceled()
        }

        // Elevated Conflict Modal Card
        Rectangle {
            anchors.centerIn: parent
            width: Math.min(parent.width - 48, 500)
            implicitHeight: modalColumn.implicitHeight + 56
            radius: 18
            color: dialog.surface
            border.width: 1
            border.color: dialog.withAlpha(dialog.warningColor, 0.55)

            MouseArea { anchors.fill: parent }

            // Subtle warm top highlight strip
            Rectangle {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                height: 64
                radius: 18
                gradient: Gradient {
                    GradientStop { position: 0.0; color: dialog.withAlpha(dialog.warningColor, dialog.isLight ? 0.14 : 0.12) }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }

            ColumnLayout {
                id: modalColumn
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: 28
                spacing: 16

                // Warning Emblem
                Rectangle {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: 48
                    Layout.preferredHeight: 48
                    radius: 14
                    color: dialog.withAlpha(dialog.warningColor, 0.16)
                    border.width: 1
                    border.color: dialog.withAlpha(dialog.warningColor, 0.42)

                    Text {
                        anchors.centerIn: parent
                        text: "\uf071"
                        color: dialog.warningColor
                        font.family: "JetBrainsMono Nerd Font"
                        font.pixelSize: 20
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6

                    Text {
                        Layout.fillWidth: true
                        text: "Shortcut Conflict"
                        color: dialog.fg
                        font.family: "Adwaita Sans"
                        font.pixelSize: 19
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                    }

                    Text {
                        Layout.fillWidth: true
                        text: "This key combination is already in use."
                        color: dialog.muted
                        font.family: "Adwaita Sans"
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                    }
                }

                // Conflict Details Box
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: detailCol.implicitHeight + 24
                    radius: 12
                    color: dialog.surfaceContainer
                    border.width: 1
                    border.color: dialog.hairline

                    ColumnLayout {
                        id: detailCol
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 8

                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            implicitWidth: keyBadgeText.implicitWidth + 20
                            implicitHeight: 28
                            radius: 7
                            color: dialog.withAlpha(dialog.accent, dialog.isLight ? 0.14 : 0.18)
                            border.width: 1
                            border.color: dialog.withAlpha(dialog.accent, 0.45)

                            Text {
                                id: keyBadgeText
                                anchors.centerIn: parent
                                text: dialog.conflict ? dialog.conflict.newDisplay : ""
                                textFormat: Text.PlainText
                                color: dialog.accent
                                font.family: "JetBrainsMono Nerd Font"
                                font.pixelSize: 12
                                font.bold: true
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: dialog.conflict
                                ? ("Currently assigned to: " + dialog.conflict.conflictingTitle)
                                : ""
                            textFormat: Text.PlainText
                            color: dialog.fg
                            font.family: "Adwaita Sans"
                            font.pixelSize: 13
                            wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                }

                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: 4
                    spacing: 10

                    Button {
                        id: replaceButton
                        objectName: "replaceConflictButton"
                        text: "Replace"
                        implicitWidth: 126
                        implicitHeight: 40
                        KeyNavigation.tab: swapButton
                        KeyNavigation.backtab: cancelButton
                        Keys.onReturnPressed: clicked()
                        Keys.onEnterPressed: clicked()
                        onClicked: dialog.resolved("replace")
                        background: Rectangle {
                            radius: 10
                            color: replaceButton.hovered ? Qt.lighter(dialog.accent, 1.12) : dialog.accent
                            border.width: replaceButton.visualFocus ? 2 : 0
                            border.color: dialog.fg
                            Behavior on color { ColorAnimation { duration: 120 } }
                        }
                        contentItem: Text {
                            text: replaceButton.text
                            color: dialog.accentFg
                            font.family: "Adwaita Sans"
                            font.pixelSize: 13
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }

                    Button {
                        id: swapButton
                        objectName: "swapConflictButton"
                        text: "Swap"
                        implicitWidth: 126
                        implicitHeight: 40
                        KeyNavigation.tab: cancelButton
                        KeyNavigation.backtab: replaceButton
                        Keys.onReturnPressed: clicked()
                        Keys.onEnterPressed: clicked()
                        onClicked: dialog.resolved("swap")
                        background: Rectangle {
                            radius: 10
                            color: swapButton.hovered ? dialog.hoverBg : dialog.surfaceContainer
                            border.width: swapButton.visualFocus ? 2 : 1
                            border.color: swapButton.visualFocus ? dialog.accent : dialog.hairline
                            Behavior on color { ColorAnimation { duration: 120 } }
                        }
                        contentItem: Text {
                            text: swapButton.text
                            color: dialog.fg
                            font.family: "Adwaita Sans"
                            font.pixelSize: 13
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }

                    Button {
                        id: cancelButton
                        objectName: "cancelConflictButton"
                        text: "Cancel"
                        implicitWidth: 112
                        implicitHeight: 40
                        KeyNavigation.tab: replaceButton
                        KeyNavigation.backtab: swapButton
                        Keys.onReturnPressed: clicked()
                        Keys.onEnterPressed: clicked()
                        onClicked: dialog.canceled()
                        background: Rectangle {
                            radius: 10
                            color: cancelButton.hovered ? dialog.hoverBg : "transparent"
                            border.width: cancelButton.visualFocus ? 2 : 1
                            border.color: cancelButton.visualFocus ? dialog.accent : dialog.hairline
                            Behavior on color { ColorAnimation { duration: 120 } }
                        }
                        contentItem: Text {
                            text: cancelButton.text
                            color: dialog.muted
                            font.family: "Adwaita Sans"
                            font.pixelSize: 13
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }
        }
    }
}
