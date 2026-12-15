package eu.fau.cs7.daceDS.SimService;

/** Final outcome of a collected scenario, including its standalone status message. */
public final class RunResult {
	private final boolean succeeded;
	private final String message;

	RunResult(boolean succeeded, String message) {
		this.succeeded = succeeded;
		this.message = message;
	}

	public boolean succeeded() {
		return succeeded;
	}

	public String message() {
		return message;
	}
}
