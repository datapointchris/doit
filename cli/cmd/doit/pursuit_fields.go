package main

// pursuitFields are every field a pursuit's record takes, in the order the
// register writes them.
var pursuitFields = []recordField{
	{
		key: "description", kind: textField, form: "",
		help: "The thing itself, in a few plain words. It titles the row where the pursuit has no resolve, so it names what you would do.",
	},
	{
		key: "reason", kind: textField, form: "",
		help: "Why it costs what it does. `doit pursuits list`, `list --dormant`, `drift` and `doit next --explain` print it, and nothing adjusts by it.",
	},
	{
		key: "delay_cost", kind: costField, form: "",
		help: "What falling behind on it costs against the rest: a number above 0, and 1 where it is left out. A pursuit wanted out of the order is paused instead.",
	},
	{
		key: "cadence", kind: textField, form: "",
		help: "One occurrence every so many whole days, such as 3d. A pursuit takes cadence or weekly_minutes, and one with neither is tracked: never due, still logged and counted.",
	},
	{
		key: "weekly_minutes", kind: wholeField, form: "",
		help: "This many minutes a week, which measures the pursuit in time, so `doit pursuits log` asks how long each sitting took.",
	},
	{
		key: "until", kind: textField, form: "As a `date`, YYYY-MM-DD.",
		help: "An end date. After it the pursuit pauses and says so.",
	},
	{
		key: "paused", kind: switchField, form: "",
		help: "Keeps the pursuit but out of the order, and the days it spends paused ask for nothing.",
	},
	{
		key: "resolve", kind: jsonField, form: "As `json`, such as {\"app\": \"life\", \"path\": \"/tasks\", \"query\": {\"limit\": 3}}.",
		help: "A read answering \"specifically what?\": {app, path, query} asks GET <app>/api/v1/<path>. One row is a decision, and several are choices.",
	},
	{
		key: "resolve_where", kind: jsonField, form: "As `json`, such as {\"category\": \"home\"}.",
		help: "Field to value pairs keeping only the rows that are this pursuit, where the app's query has no filter for it.",
	},
	{
		key: "choices_shown", kind: wholeField, form: "",
		help: "How many choices to show where three is not the number. It also lists them under the pursuit on the desk panel.",
	},
	{
		key: "items", kind: textField, form: "",
		help: "The key holding the rows where the read nests them.",
	},
	{
		key: "label", kind: textField, form: "",
		help: "The field of each row to show.",
	},
	{
		key: "id", kind: textField, form: "",
		help: "The field of each row that fills {id} in view and on_log.",
	},
	{
		key: "context", kind: pathsField, form: "Repeat it for each `path`.",
		help: "Where the item lives, shown after its title: one dotted path or several. A number indexes a list, as in projects.0.name.",
	},
	{
		key: "detail", kind: textField, form: "",
		help: "The field to take a one-sentence gist from. `doit next --json` and the journal entry carry it, and the row does not.",
	},
	{
		key: "view", kind: textField, form: "",
		help: "A command that opens the item in full, with {id} filled in. doit prints it and never runs it.",
	},
	{
		key: "on_log", kind: textField, form: "",
		help: "A command `doit pursuits log` runs once it has named the item, such as completing the task, with {id} filled in.",
	},
	{
		key: "evidence", kind: jsonField, form: "As `json`, such as {\"app\": \"life\", \"path\": \"/tasks\", \"query\": {\"status\": \"completed\"}}.",
		help: "A read written as resolve is, answering rows of what got done, so a pursuit done in its own app stops being offered. It must reach back to the zero point, because each day a limit drops is owed.",
	},
	{
		key: "evidence_time", kind: textField, form: "",
		help: "The timestamp field on each evidence row.",
	},
	{
		key: "evidence_items", kind: textField, form: "",
		help: "The key holding the evidence rows where they are nested.",
	},
	{
		key: "evidence_where", kind: jsonField, form: "As `json`, such as {\"category\": \"home\"}.",
		help: "Field to value pairs selecting the evidence rows that count.",
	},
	{
		key: "groups", kind: jsonField, form: "As `json`, such as {\"morning\": {\"stretch\": {\"description\": \"Stretch\"}}}.",
		help: "A heading: group name to {item id: item}, with the one pace over them that any item done pays. Each item takes a description, an optional command and evidence. `doit next` offers an item from the group done longest ago.",
	},
	{
		key: "notes", kind: textField, form: "",
		help: "Your own words about it. A comment typed above its entry in `doit pursuits edit` lands here, and the edit shows it there again. Nothing reads it.",
	},
}
