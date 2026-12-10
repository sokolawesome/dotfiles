function ls
    if command -q eza
        command eza -a --icons $argv
    else
        command ls $argv
    end
end
