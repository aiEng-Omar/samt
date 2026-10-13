package app;

public record Session(String user) {
    public boolean expired(long now) {
        return now > 0;
    }
}
