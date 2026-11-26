using Microsoft.Extensions.Options;
using MyWhooshGarminSync.Configuration;

namespace MyWhooshGarminSync.Services;

public class FitFixException(string message) : Exception(message);

public class FitService(IOptions<FitFixSettings> options, ILogger<FitService> logger)
{
    public Task<byte[]> FixFitAsync(byte[] content, string activityName = "MyWhoosh Ride", CancellationToken cancellationToken = default)
    {
        if (!options.Value.Enabled)
            return Task.FromResult(content);

        logger.LogWarning("FIT-Korrektur ist aktiviert, aber es ist noch keine C#-FIT-Rewrite-Bibliothek eingebunden. Datei wird unverändert hochgeladen.");
        return Task.FromResult(content);
    }
}