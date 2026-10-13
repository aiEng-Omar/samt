package app

data class Session(val user: String, val opened: Long)

class Auth(private val store: Store) {
    fun login(user: String, password: String): Session? {
        if (!store.check(user, password)) return null
        return Session(user, Clock.now())
    }
}

interface Store {
    fun check(user: String, password: String): Boolean
}

object Clock {
    fun now(): Long = System.currentTimeMillis()
}

fun Session.describe(): String = "$user since $opened"
