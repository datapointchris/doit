package main

// goalFields are the goal settings that `doit goals set` takes a flag for, in
// the order a goal holds them. The service fills unit from the measure, and
// --minutes-per-unit sets rate_basis.
var goalFields = []recordField{
	{
		key: "statement", kind: textField, form: "",
		help: "What the goal is for, in your words.",
	},
	{
		key: "measure", kind: textField, form: "",
		help: "What the goal counts: pursuit, life.habit_completions, life.books_finished, learning.items_done, producer.steps_done, slate.records_started, warehouse.hours_with_claude_in_repos or doit.share_done.",
	},
	{
		key: "measure_of", kind: textField, form: "",
		help: "What the measure counts: a pursuit's name, a habit's id, a learning track's name, a slate pursuit's number, or repo names, comma-separated, such as budget,investor.",
	},
	{
		key: "pursuit", kind: textField, form: "",
		help: "The pursuit the goal paces. A pursuit takes one goal at a time.",
	},
	{
		key: "target", kind: costField, form: "",
		help: "The count the goal means to reach by its end, in its unit.",
	},
	{
		key: "starts_on", kind: textField, form: "As a `date`, YYYY-MM-DD.",
		help: "The first day of the first period: a Monday, or the first of a month. Where left out, the goal's own start, or for a new goal the period holding today.",
	},
	{
		key: "ends_on", kind: textField, form: "As a `date`, YYYY-MM-DD.",
		help: "The last day of the last period. A goal without one runs on.",
	},
	{
		key: "period", kind: textField, form: "",
		help: "How long each period runs: a whole number of Monday weeks or calendar months, such as `1w`, `2w` or `1mo`.",
	},
	{
		key: "amount", kind: costField, form: "",
		help: "What each period asks, in the unit. Where left out, the target divided over the periods left.",
	},
	{
		key: "floor", kind: costField, form: "",
		help: "The least a period may do and still count as kept, in the unit.",
	},
	{
		key: "minutes_per_unit", kind: textField, form: "As a `number`, or the word measured.",
		help: "An app measure's minutes for one unit, which prices the amount in its pursuit's time. measured takes the rate the closed periods logged.",
	},
}
