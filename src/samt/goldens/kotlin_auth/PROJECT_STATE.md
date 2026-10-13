# PROJECT_STATE -- kotlin_auth

## Current phase
Phase 2

## Done
- src/main/kotlin/app/Auth.kt -- Auth with login() and logout(), Session, Clock

## Structure notes
A Gradle layout without the build file: src/main/kotlin/app. logout() was
deleted when sessions became expiring and the Done line was never updated.

## Next step
Write describe().

## Protected rules
Passwords are never logged.
