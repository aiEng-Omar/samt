# FINAL_RESULT -- csharp_auth

## Phase 1 -- Auth
- `App/Auth.cs` defines `public class Auth`: a user logs in with a password
- `App/Auth.cs` defines `public interface IStore`: sessions are kept somewhere

## Phase 2 -- Sessions and the entry point
- `App/Session.cs` defines `public record Session`: a login opens a session
- `Program.cs` defines `void Run`: the program runs a login from the command line
