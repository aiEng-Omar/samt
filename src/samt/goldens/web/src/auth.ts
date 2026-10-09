export class Session {
  constructor(public readonly token: string) {}

  expired(now: number): boolean {
    return now > 0;
  }
}

export function login(user: string, password: string): Session {
  return new Session(`${user}:${password}`);
}
