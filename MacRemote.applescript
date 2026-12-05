-- Mac Remote: click to start the remote server, click again to stop it.
on run
	set py to POSIX path of (path to resource "remote.py")
	set logf to (POSIX path of (path to home folder)) & "Library/Logs/MacRemote.log"
	-- The backslash keeps this pattern from matching the shell that runs pgrep itself.
	set pat to "'remote\\.py --port 8765'"
	set isOn to (do shell script "/usr/bin/pgrep -f " & pat & " >/dev/null && echo 1 || echo 0")

	if isOn is "1" then
		do shell script "/usr/bin/pkill -f " & pat & "; exit 0"
		display dialog "Mac Remote is now OFF." with title "Mac Remote" buttons {"OK"} default button 1 giving up after 4
		return
	end if

	do shell script "/usr/bin/python3 -u " & quoted form of py & " --port 8765 --prompt-ax > " & quoted form of logf & " 2>&1 &"

	set links to ""
	repeat 40 times
		delay 0.25
		try
			set links to (do shell script "/usr/bin/grep -o 'http://[^ ]*' " & quoted form of logf)
		end try
		if links is not "" then exit repeat
	end repeat

	if links is "" then
		set tailText to ""
		try
			set tailText to (do shell script "/usr/bin/tail -n 5 " & quoted form of logf)
		end try
		display dialog "Mac Remote could not start." & return & return & tailText with title "Mac Remote" buttons {"OK"} default button 1 with icon caution
		return
	end if

	set needsAX to (do shell script "/usr/bin/grep -c 'Accessibility permission is NOT granted' " & quoted form of logf & "; exit 0")
	if needsAX is not "0" then
		set r to display dialog "Mac Remote needs permission to control the mouse and keyboard." & return & return & "Turn on \"Mac Remote\" in System Settings > Privacy & Security > Accessibility. Then click the Mac Remote icon twice (off, then on)." with title "Mac Remote" buttons {"Later", "Open Settings"} default button 2 with icon caution
		if button returned of r is "Open Settings" then
			do shell script "/usr/bin/open 'x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility'"
		end if
		return
	end if

	set r to display dialog "Mac Remote is ON." & return & return & "Open one of these on your phone:" & return & links & return & return & "Click the Mac Remote icon again to turn it off." with title "Mac Remote" buttons {"Copy link", "OK"} default button 2 giving up after 30
	if button returned of r is "Copy link" then
		set the clipboard to (paragraph -1 of links)
	end if
end run
