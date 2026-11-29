#!/usr/bin/osascript
-- Add a to-do, named by the first argument, to the default list in Reminders.
on run argv
	tell application "Reminders" to make new reminder at end of reminders of default list with properties {name:item 1 of argv}
	return -- osascript prints what the script returns: nothing.
end run
