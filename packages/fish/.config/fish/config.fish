if not set -q DOTFILES_PATH
    set -l config_dir (path dirname (path resolve (status filename)))
    set -gx DOTFILES_PATH (path resolve "$config_dir/../../../..")
end

if not set -q EDITOR; and command -q micro
    set -gx EDITOR micro
end

fish_add_path -g ~/.local/bin ~/go/bin /usr/local/go/bin
set -g fish_greeting

status is-interactive; and _dotfiles_integrations
