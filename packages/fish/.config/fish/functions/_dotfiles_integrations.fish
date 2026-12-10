function _dotfiles_integrations
    if command -q bat
        set -q MANPAGER; or set -gx MANPAGER "bat -plman"
        abbr -a --position anywhere -- --help '--help | bat -plhelp'
        abbr -a --position anywhere -- -h '-h | bat -plhelp'
    end

    command -q zoxide; and zoxide init fish | source
    command -q fzf; and fzf --fish 2>/dev/null | source
    if command -q starship
        if not set -q STARSHIP_CONFIG; and test -f $__fish_config_dir/../starship/starship.toml
            set -gx STARSHIP_CONFIG (path resolve $__fish_config_dir/../starship/starship.toml)
        end
        starship init fish | source
    end
end
