import Foundation

protocol Store {
    func check(_ user: String, _ password: String) -> Bool
    func drop(_ user: String)
}

final class Auth {
    private let store: Store

    init(store: Store) {
        self.store = store
    }

    func login(_ user: String, _ password: String) -> (user: String, opened: Date)? {
        guard store.check(user, password) else { return nil }
        return (user, Date())
    }
}

extension Auth {
    func logout(_ user: String) {
        store.drop(user)
    }
}
