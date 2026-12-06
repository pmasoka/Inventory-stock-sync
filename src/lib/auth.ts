const TOKEN_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJhY2MiOjEsImVudCI6MSwiZXhwIjoxNzk5MDYyNDQ3LCJpZCI6Ijk2MzdkZGVjLTM5Y2YtNGVjYS1hMWEwLTQ4ZDliYzIwOGJhMiIsImlpZCI6NzcwNDE5MCwib2lkIjoxNzE2MTg2LCJzIjoxOCwic2lkIjoiZWVjMTU3MDctZjQyNC00MzBlLThhZDYtNmM2OTE3MjYzM2YwIiwidCI6dHJ1ZSwidWlkIjo3NzA0MTkwfQ.T_3KW66-WOgomvOpKPcsYR0lIE4hsjaxro9Ghhfs9hA";

export function saveToken(token: string): void {
  sessionStorage.setItem(TOKEN_KEY, token);
}

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function removeToken(): void {
  sessionStorage.removeItem(TOKEN_KEY);
}