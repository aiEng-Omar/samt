namespace App
{
    public class Auth
    {
        private readonly IStore _store;

        public Auth(IStore store)
        {
            _store = store;
        }

        public Session Login(string user, string password)
        {
            return _store.Check(user, password) ? new Session(user) : null;
        }

        public void Logout(Session session)
        {
            _store.Drop(session.User);
        }
    }
}
