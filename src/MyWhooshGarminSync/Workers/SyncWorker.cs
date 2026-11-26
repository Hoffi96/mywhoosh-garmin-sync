using Microsoft.Extensions.Options;
using MyWhooshGarminSync.Configuration;
using MyWhooshGarminSync.Services;

namespace MyWhooshGarminSync.Workers;

public class SyncWorker(IServiceScopeFactory scopeFactory, IOptions<SyncSettings> options, ILogger<SyncWorker> logger) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        while (!stoppingToken.IsCancellationRequested)
        {
            try
            {
                using var scope = scopeFactory.CreateScope();
                var syncService = scope.ServiceProvider.GetRequiredService<SyncService>();
                var (created, updated) = await syncService.RefreshActivitiesAsync(cancellationToken: stoppingToken);
                logger.LogInformation("Automatischer MyWhoosh-Scan: {Created} neu, {Updated} aktualisiert.", created, updated);
                await syncService.SyncPendingAsync(cancellationToken: stoppingToken);
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch (Exception exception)
            {
                logger.LogError(exception, "Automatischer Sync fehlgeschlagen.");
            }

            await Task.Delay(TimeSpan.FromMinutes(options.Value.IntervalMinutes), stoppingToken);
        }
    }
}