# FINAL_RESULT -- java_auth

## Phase 1 -- Auth
- `src/main/java/app/Auth.java` defines `public class Auth`: a user logs in with a password
- `src/main/java/app/Auth.java` defines `void logout`: a session is closed

## Phase 2 -- Sessions
- `src/main/java/app/Session.java` defines `public record Session`: a login opens a session
- `src/main/java/app/Store.java` defines `public interface Store`: sessions are kept somewhere
