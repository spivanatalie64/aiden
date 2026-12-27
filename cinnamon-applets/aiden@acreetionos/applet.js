// aiden@acreetionos
// Why: the top bar is where glanceable state lives, and Aiden's state
// that matters is one question — is the NGI_enable token present on
// ssh-us, and does the NVIDIA endpoint answer? This applet is that
// harness as a dropdown menu in the panel. Clicking the icon toggles
// the dropdown; it never launches a separate window by itself. The
// desktop app is a separate menu item, for when you actually want to
// type a question.
//
// The token value never reaches this machine: status comes from
// aiden_nvidia.py running on ssh-us, which prints only
// token_present/model. That keeps the secret on the box that owns it.

const Applet = imports.ui.applet;
const Lang = imports.lang;
const St = imports.gi.St;
const PopupMenu = imports.ui.popupMenu;
const GLib = imports.gi.GLib;
const Gio = imports.gi.Gio;

const HELPER = "python3 ~/.tools/aiden/aiden_nvidia.py";
const APP_PATH = "/home/natalie/.local/bin/aiden-chat";

class AidenApplet extends Applet.IconApplet {
    constructor(orientation, panel_height, instance_id) {
        super(orientation, panel_height, instance_id);

        // The installed aiden.svg (desktop/install.sh puts it in the
        // hicolor theme). Fall back to a stock symbolic icon so the
        // panel never shows a broken glyph if the theme cache lags.
        let iconName = "xsi-help-discuss-symbolic";
        try {
            if (St.IconTheme.get_default().has_icon("aiden")) {
                iconName = "aiden";
            }
        } catch (e) { /* default fallback stands */ }
        this.set_applet_icon_name(iconName);
        this.set_applet_tooltip(_("Aiden — NVIDIA harness (NGI_enable on ssh-us)"));

        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this.menu = new Applet.AppletPopupMenu(this, orientation);
        this.menuManager.addMenu(this.menu);

        this._titleItem = new PopupMenu.PopupMenuItem(_("Aiden — NVIDIA harness"), { reactive: false });
        this.menu.addMenuItem(this._titleItem);

        this._tokenItem = new PopupMenu.PopupMenuItem(_("NGI_enable (ssh-us): checking…"), { reactive: false });
        this.menu.addMenuItem(this._tokenItem);

        this._modelItem = new PopupMenu.PopupMenuItem(_("Model: …"), { reactive: false });
        this.menu.addMenuItem(this._modelItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        // Absolute path, not PATH lookup: panel-spawned processes do
        // not reliably inherit the interactive shell's PATH.
        let openItem = new PopupMenu.PopupIconMenuItem(_("Open Aiden"), iconName, St.IconType.SYMBOLIC);
        openItem.connect('activate', Lang.bind(this, function() {
            GLib.spawn_command_line_async(APP_PATH);
        }));
        this.menu.addMenuItem(openItem);

        let refreshItem = new PopupMenu.PopupIconMenuItem(_("Refresh token status"), "xsi-view-refresh", St.IconType.SYMBOLIC);
        refreshItem.connect('activate', Lang.bind(this, function() {
            this._refreshStatus();
        }));
        this.menu.addMenuItem(refreshItem);

        let pingItem = new PopupMenu.PopupIconMenuItem(_("Ping NVIDIA endpoint (tiny chat)"), "xsi-network", St.IconType.SYMBOLIC);
        pingItem.connect('activate', Lang.bind(this, function() {
            this._ping();
        }));
        this.menu.addMenuItem(pingItem);
    }

    on_applet_clicked(event) {
        // Refresh on open so the dropdown is never showing yesterday's
        // answer about a token that may have just been rotated.
        this.menu.toggle();
        if (this.menu.isOpen) {
            this._refreshStatus();
        }
    }

    _setToken(text) {
        this._tokenItem.label.text = text;
    }

    _runHelper(mode, onDone) {
        // bash -lc, because ssh-us is a function in the local ~/.bashrc
        // (it wraps sshpass + the US server password). Same launch
        // shape vision-relay uses; the password never enters this file.
        let argv = ["bash", "-lc", "ssh-us '" + HELPER + " " + mode + "'"];
        let proc = new Gio.Subprocess({
            argv: argv,
            flags: Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
        });
        proc.init(null);
        proc.communicate_utf8_async(null, null, Lang.bind(this, function(p, res) {
            let out = "";
            try {
                let result = p.communicate_utf8_finish(res);
                out = result[0] || "";
            } catch (e) {
                onDone(null, String(e));
                return;
            }
            // Helper stdout is one JSON line; ssh banners (if any) go
            // to stderr, but take the last JSON-looking line anyway so
            // a stray banner can never break the dropdown.
            let lines = out.split("\n");
            for (let i = lines.length - 1; i >= 0; i--) {
                let line = lines[i].trim();
                if (line.startsWith("{")) {
                    try {
                        onDone(JSON.parse(line), null);
                        return;
                    } catch (e) { /* keep scanning upward */ }
                }
            }
            onDone(null, "helper returned no JSON");
        }));
    }

    _refreshStatus() {
        this._setToken(_("NGI_enable (ssh-us): checking…"));
        this._runHelper("status", Lang.bind(this, function(data, err) {
            if (!data) {
                this._setToken(_("NGI_enable (ssh-us): status check failed"));
                this._modelItem.label.text = _("Model: unknown") + (err ? " (" + err + ")" : "");
                return;
            }
            this._setToken(data.token_present
                ? _("NGI_enable (ssh-us): present")
                : _("NGI_enable (ssh-us): MISSING on ssh-us"));
            this._modelItem.label.text = _("Model: ") + (data.model || "?");
        }));
    }

    _ping() {
        this._setToken(_("NGI_enable (ssh-us): pinging NVIDIA…"));
        this._runHelper("probe", Lang.bind(this, function(data, err) {
            if (!data) {
                this._setToken(_("NVIDIA ping failed: ") + (err || "no reply"));
                return;
            }
            if (data.ok) {
                this._setToken(_("NVIDIA: HTTP ") + data.http + _(" — answered ") + JSON.stringify(data.content || ""));
                if (data.model) {
                    this._modelItem.label.text = _("Model: ") + data.model;
                }
            } else {
                this._setToken(_("NVIDIA: HTTP ") + (data.http || "?") + " — " + (data.error || "error"));
            }
        }));
    }
}

function main(metadata, orientation, panel_height, instance_id) {
    return new AidenApplet(metadata, orientation, panel_height, instance_id);
}
