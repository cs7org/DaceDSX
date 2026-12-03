package eu.fau.cs7.daceDS.SimService;

interface WrapperExecution {
    void start();
    void join() throws InterruptedException;
    void join(long timeoutMs) throws InterruptedException;
    boolean isAlive();
    boolean isRunning();
    boolean hasStartFailed();
    long getExitVal();
    void terminate();

    default boolean awaitStartup(long timeoutMs) throws InterruptedException {
        return !hasStartFailed() && (isRunning() || getExitVal() == 0);
    }
}
