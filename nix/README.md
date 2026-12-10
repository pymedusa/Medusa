# Nix and NixOS

The flake provides `packages.<system>.medusa` (also `default`), a default app,
configuration checks, and `nixosModules.default` for x86_64 and aarch64 Linux.
It builds the Python environment from `uv.lock`, generated from `requirements.txt`,
and applies the downstream diffs in `medusa/patches` to the installed packages.
The built frontend is included, just like the Docker image. FFmpeg, MediaInfo and 7-Zip are on the application's PATH.

```sh
nix build
mkdir -p "$HOME/.local/share/medusa"
nix run . -- --nolaunch --datadir="$HOME/.local/share/medusa"
nix flake check
```

Add the flake as an input to your NixOS configuration:

```nix
inputs.medusa.url = "github:pymedusa/Medusa";
```

Import `inputs.medusa.nixosModules.default` into your host modules, then configure:

```nix
services.medusa = {
  enable = true;
  settings = {
    General = {
      web_port = 8081;
      web_host = "127.0.0.1";
      root_dirs = [ "/srv/tv" "/srv/anime" ];
      naming_pattern = "%SN - S%0SE%0E - %EN";
    };
    Subtitles = {
      use_subtitles = true;
      subtitles_languages = [ "eng" ];
    };
  };
  secretsFile = "/run/secrets/medusa.ini";
};
```

`settings` mirrors **every** section and key in `config.ini`, including dynamic
provider sections and nested sections. Use exact section/key spelling from your
existing file. Strings, integers, floats, booleans (serialized as `1`/`0`), and
lists are supported. Empty strings and empty/single-element lists stay distinct;
ConfigObj handles quoting, commas, Unicode and multiline values.
`General.root_dirs` takes only directory paths: the first is the default, and the
module inserts Medusa's default-directory index automatically. Use `[]` to clear
the roots, or omit the setting to preserve the runtime value. No `0|` prefix is
needed; current Medusa stores the index and paths as a ConfigObj list.
Other structured values that Medusa stores as encoded strings must still use
that string format.
This configures application settings, not library/database records such as shows.

Startup merges existing config, then Nix settings, then the secrets INI file.
Declared values are reapplied on every service start. UI changes to other keys
persist; removing a Nix declaration leaves its last persisted value in place.
Medusa can still write its config during operation. Automatic self-updates and
browser launch default to disabled; update the flake input and rebuild to upgrade.
Application code in the Nix store is immutable.

You can reference individual secrets inline without a combined secrets INI file.
For example, with [sops-nix](https://github.com/Mic92/sops-nix) already configured
in your host (including its encrypted source and decryption key):

```nix
{ config, ... }: {
  sops.secrets.medusa-password.restartUnits = [ "medusa.service" ];
  services.medusa = {
    enable = true;
    settings.General.web_password = {
      _secret = config.sops.secrets.medusa-password.path;
    };
  };
}
```

`_secret` references work for scalar values, nested provider settings and list
items. They contain an absolute runtime path, never the plaintext. systemd loads
each referenced file as a credential, so the source can remain root-readable.
The service resolves references at startup and strips one trailing newline.
Only paths enter the Nix store. sops-nix still manages individual runtime secret
files; no `services.medusa.secretsFile` is needed. Other secret managers can use
the same interface; arrange for their files to exist before Medusa starts.
Do not use `builtins.readFile` on secrets in Nix expressions.

For the optional combined runtime secrets file, the contents can be:

```ini
[General]
web_password = your-password
api_key = your-api-key
```

Use a quoted absolute path for `secretsFile`, not a Nix path literal. systemd
loads the file as a credential, allowing the original to be root-readable only.
It is merged into a mode-0600 config in the service data directory. Values in
`settings` are public in the Nix store. A missing secrets file prevents startup.
After rotating secrets at the same path, restart `medusa.service`.

Supply passwords and `General.git_token` as plaintext in the runtime credential
files. When Medusa's configuration encryption is enabled, the service encodes
those settings before writing `config.ini`. Changing the encryption key or
turning encryption on or off also converts passwords already saved through the UI.

The service defaults to user/group `medusa` and `/var/lib/medusa`. Override
`dataDir`, `user`, `group`, `package` and `extraArgs` as needed. Custom users and
groups must already be declared in NixOS. Give the service account access to
media and download directories (for example with a shared group). No firewall
ports are opened automatically. CLI arguments take precedence over INI settings;
avoid overriding the managed config/data paths in `extraArgs`.
