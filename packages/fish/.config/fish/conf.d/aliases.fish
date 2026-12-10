status is-interactive || return

command -q bat; and alias cat='bat'
alias mdf='manage_df'
command -q just; and alias j='just default'
command -q ncdu; and alias ncdu='ncdu --color dark'
