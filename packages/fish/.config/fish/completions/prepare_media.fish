complete -e -c prepare_media

complete -c prepare_media \
    -s h -l help \
    -d "show this help message"

complete -c prepare_media -n "__fish_is_first_arg" -k -f -a "(__fish_complete_directories)"
for suffix in mkv mp4 avi
    complete -c prepare_media -n "__fish_is_first_arg" -k -f -a "(__fish_complete_suffix .$suffix | string match -i -- '*.$suffix')"
end
