import { login } from "../auth";

export default function App() {
  const session = login("demo", "demo");
  return <main>{session.token}</main>;
}
