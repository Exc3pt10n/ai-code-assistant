/** A word and how often it occurs. */
export interface WordCount {
  word: string;
  count: number;
}

export function topWords(text: string, n: number): WordCount[] {
  throw new Error("not implemented yet");
}
