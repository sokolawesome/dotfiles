#
# ~/.bashrc
#

# If not running interactively, don't do anything
[[ $- != *i* ]] && return

if [[ $OSTYPE == linux* ]]; then
    alias ls='ls --color=auto'
    alias grep='grep --color=auto'
fi
PS1='[\u@\h \W]\$ '
