package main

import (
	"errors"
	"fmt"
	"strconv"

	"github.com/spf13/cobra"
	"github.com/spf13/pflag"

	"github.com/datapointchris/goclikit"
)

// minutesAboveZero is a flag's value that refuses zero and below as it refuses
// a word, so both get the one sentence that refusedFlag writes.
type minutesAboveZero int

func (m *minutesAboveZero) String() string { return strconv.Itoa(int(*m)) }

// Type is what the help prints after the flag's name.
func (m *minutesAboveZero) Type() string { return "int" }

func (m *minutesAboveZero) Set(text string) error {
	minutes, err := strconv.Atoi(text)
	if err != nil {
		return err
	}
	if minutes < 1 {
		return errors.New("it is not above 0")
	}
	*m = minutesAboveZero(minutes)
	return nil
}

func (m *minutesAboveZero) takes() string { return "a whole number of minutes above 0" }

// refusedFlag is the usage error for a flag that cobra could not read. A
// refused value is worded by what the flag takes and what was typed, because
// pflag's own sentence quotes the Go function that refused it.
func refusedFlag(_ *cobra.Command, err error) error {
	var refused *pflag.InvalidValueError
	if !errors.As(err, &refused) {
		return goclikit.UsageError(err)
	}
	flag := refused.GetFlag()
	return goclikit.UsageError(fmt.Errorf("--%s takes %s, not %q", flag.Name, whatFlagTakes(flag.Value), refused.GetValue()))
}

func whatFlagTakes(value pflag.Value) string {
	if said, ok := value.(interface{ takes() string }); ok {
		return said.takes()
	}
	switch value.Type() {
	case "int":
		return "a whole number"
	case "bool":
		return "true or false"
	}
	return "a " + value.Type()
}
