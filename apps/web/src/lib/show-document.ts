/** These legacy URLs identify one existing show, never the series collection. */
export function isShowDocument(pathname: string) {
  return /(?:^|\/)home\/(?:displayShow|editShow|snatchSelection|testRename)\/?$/.test(pathname);
}
export function validShowSlug(slug: string) {
  return /^(?:tvdb|tvmaze|tmdb|imdb)[1-9][0-9]*$/.test(slug);
}
export function showDocumentSlug(search: string): string | null {
  const values = new URLSearchParams(search).getAll("showslug");
  return values.length === 1 && validShowSlug(values[0]!) ? values[0]! : null;
}
