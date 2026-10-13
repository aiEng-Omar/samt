package app;

@Service
public class Auth {
    private final Store store;

    public Auth(Store store) {
        this.store = store;
    }

    public Session login(String user, String password) {
        if (!store.check(user, password)) {
            return null;
        }
        return new Session(user);
    }

    void logout(Session session) {
        store.drop(session.user());
    }
}
