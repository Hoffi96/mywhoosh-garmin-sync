using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;
using MyWhooshGarminSync.Configuration;
using MyWhooshGarminSync.Data;
using MyWhooshGarminSync.Entities;

namespace MyWhooshGarminSync.Services;

public class SyncService(AppDbContext db, MyWhooshClient myWhoosh, FitService fitService, GarminConnectClient garmin, IOptions<SyncSettings> options, ILogger<SyncService> logger)
{
    public async Task<(int Created, int Updated)> RefreshActivitiesAsync(int? limit = null, CancellationToken cancellationToken = default)
    {
        var rawActivities = await myWhoosh.GetActivitiesAsync(limit ?? options.Value.ActivityLimit, cancellationToken);
        var created = 0;
        var updated = 0;

        foreach (var raw in rawActivities)
        {
            try
            {
                var parsed = MyWhooshClient.ParseActivity(raw);
                var existing = await db.Activities.FirstOrDefaultAsync(x => x.MyWhooshId == parsed.MyWhooshId, cancellationToken);
                await UpsertActivityAsync(parsed, cancellationToken);

                if (existing is null) created++;
                else updated++;
            }
            catch (Exception exception)
            {
                logger.LogWarning(exception, "Aktivität konnte nicht verarbeitet werden.");
            }
        }

        return (created, updated);
    }

    public async Task<Activity> SyncActivityAsync(int activityId, CancellationToken cancellationToken = default)
    {
        var activity = await db.Activities.FindAsync([activityId], cancellationToken)
            ?? throw new KeyNotFoundException("Aktivität nicht gefunden.");

        if (activity.SyncStatus == "synced")
            return activity;

        activity.SyncStatus = "syncing";
        activity.SyncError = null;
        await db.SaveChangesAsync(cancellationToken);

        try
        {
            var fitBytes = await myWhoosh.DownloadFitAsync(activity.MyWhooshId, cancellationToken);
            fitBytes = await fitService.FixFitAsync(fitBytes, activity.Name, cancellationToken);

            var filename = $"mywhoosh_{activity.MyWhooshId}.fit";
            activity.GarminActivityId = await garmin.UploadFitAsync(fitBytes, filename, cancellationToken);
            activity.SyncStatus = "synced";
            activity.SyncedAt = DateTime.UtcNow;
            await db.SaveChangesAsync(cancellationToken);

            logger.LogInformation("Aktivität {MyWhooshId} erfolgreich zu Garmin synchronisiert.", activity.MyWhooshId);
        }
        catch (Exception exception)
        {
            activity.SyncStatus = "failed";
            activity.SyncError = exception.Message[..Math.Min(exception.Message.Length, 4000)];
            await db.SaveChangesAsync(cancellationToken);
            logger.LogError(exception, "Sync fehlgeschlagen für Aktivität {MyWhooshId}.", activity.MyWhooshId);
        }

        return activity;
    }

    public async Task<List<Activity>> SyncPendingAsync(int? limit = null, CancellationToken cancellationToken = default)
    {
        var query = db.Activities
            .Where(x => x.SyncStatus == "pending" || x.SyncStatus == "failed")
            .OrderByDescending(x => x.StartTime)
            .ThenByDescending(x => x.Id);

        if (limit.HasValue)
            query = query.Take(limit.Value);

        var activities = await query.ToListAsync(cancellationToken);
        var results = new List<Activity>();

        foreach (var activity in activities)
            results.Add(await SyncActivityAsync(activity.Id, cancellationToken));

        return results;
    }

    private async Task<Activity> UpsertActivityAsync(Activity parsed, CancellationToken cancellationToken)
    {
        var activity = await db.Activities.FirstOrDefaultAsync(x => x.MyWhooshId == parsed.MyWhooshId, cancellationToken);

        if (activity is null)
        {
            activity = new Activity { MyWhooshId = parsed.MyWhooshId };
            db.Activities.Add(activity);
        }

        activity.Name = parsed.Name;
        activity.StartTime = parsed.StartTime;
        activity.DurationSeconds = parsed.DurationSeconds;
        activity.DistanceMeters = parsed.DistanceMeters;
        activity.AveragePowerWatts = parsed.AveragePowerWatts;
        activity.MaxPowerWatts = parsed.MaxPowerWatts;
        activity.AverageHeartRate = parsed.AverageHeartRate;
        activity.MaxHeartRate = parsed.MaxHeartRate;
        activity.AverageCadence = parsed.AverageCadence;
        activity.TotalWorkKj = parsed.TotalWorkKj;
        activity.TrainingStressScore = parsed.TrainingStressScore;
        activity.IntensityFactor = parsed.IntensityFactor;
        activity.RawPayload = parsed.RawPayload;
        activity.UpdatedAt = DateTime.UtcNow;

        if (activity.SyncStatus != "synced")
            activity.SyncStatus = "pending";

        await db.SaveChangesAsync(cancellationToken);
        return activity;
    }
}