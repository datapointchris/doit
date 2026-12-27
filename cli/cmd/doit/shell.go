package main

import (
	"fmt"
	"strings"

	"github.com/datapointchris/goclikit"
	"github.com/spf13/cobra"
)

// shells are the shells doit prints a completion for.
var shells = []string{"zsh"}

func newShellCommand() *cobra.Command {
	cmd := goclikit.StartsNoUpdateCheck(goclikit.AsNamespace(&cobra.Command{
		Use:   "shell",
		Short: "What your shell loads from doit: completion",
		Long: "What your shell loads from doit: completion.\n\n" +
			"It prints a script for your rc, and no shell waits on the service. A Tab reads the\n" +
			"pursuit names this desk last fetched from the service.",
		Example: "  eval \"$(doit shell completion zsh)\"  in your rc: completion for the verbs and your pursuit names",
		GroupID: thisMachine,
	}))
	cmd.AddCommand(newShellCompletionCommand())
	return cmd
}

func newShellCompletionCommand() *cobra.Command {
	return &cobra.Command{
		Use:   "completion <shell>",
		Short: "Print the completion script for the verbs and your pursuit names",
		Long: "Print the completion script for the verbs and your pursuit names.\n\n" +
			"Each Tab runs `doit __complete`, which answers from this binary's commands and from\n" +
			"the names file on this desk, and asks no service. The script's first line is its\n" +
			"#compdef tag, so it can be sourced or autoloaded from your fpath as `_doit`.",
		Example:   "  doit shell completion zsh  print the script, for `eval \"$(doit shell completion zsh)\"` in your rc",
		Args:      oneShell("completion"),
		ValidArgs: shells,
		RunE: func(cmd *cobra.Command, _ []string) error {
			return cmd.Root().GenZshCompletion(cmd.OutOrStdout())
		},
	}
}

// oneShell takes exactly one argument naming a shell in shells, and refuses any
// other as a usage mistake naming the ones there are.
func oneShell(kind string) cobra.PositionalArgs {
	return func(_ *cobra.Command, args []string) error {
		if len(args) != 1 {
			return goclikit.UsageError(fmt.Errorf("name the shell to print the %s for: %s", kind, strings.Join(shells, ", ")))
		}
		for _, shell := range shells {
			if args[0] == shell {
				return nil
			}
		}
		return goclikit.UsageError(fmt.Errorf("no %s for %s; doit generates: %s", kind, args[0], strings.Join(shells, ", ")))
	}
}
