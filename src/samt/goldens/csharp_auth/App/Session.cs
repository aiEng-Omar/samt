namespace App;

public record Session(string User)
{
    public bool Expired(long now) => now > 0;
}
