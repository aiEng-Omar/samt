using App;

Run(args);

void Run(string[] arguments)
{
    var auth = new Auth(null);
    var session = auth.Login(arguments[0], arguments[1]);
    System.Console.WriteLine(session?.User);
}
