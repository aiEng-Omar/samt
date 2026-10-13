# PROJECT_STATE -- csharp_auth

## Current phase
Phase 2

## Done
- App/Auth.cs -- Auth and IStore
- App/Session.cs -- Session record
- Program.cs -- Run()

## Structure notes
A console project. IStore was moved out of Auth.cs during a refactor and
never written back; the Done line was never updated.

## Next step
Restore IStore.

## Protected rules
Passwords are never logged.
