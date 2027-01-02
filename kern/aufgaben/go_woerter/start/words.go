package words

// WordCount is a word and how often it occurs.
type WordCount struct {
	Word  string
	Count int
}

// TopWords is not implemented yet.
func TopWords(text string, n int) []WordCount {
	return []WordCount{{Word: "?", Count: -1}}
}
