using System.ComponentModel.DataAnnotations;

namespace MyWhooshGarminSync.Entities;

public class Activity
{
    public int Id { get; set; }

    [MaxLength(128)]
    public string MyWhooshId { get; set; } = string.Empty;

    [MaxLength(255)]
    public string Name { get; set; } = "MyWhoosh Activity";

    public DateTime? StartTime { get; set; }
    public int? DurationSeconds { get; set; }
    public double? DistanceMeters { get; set; }
    public double? AveragePowerWatts { get; set; }
    public double? MaxPowerWatts { get; set; }
    public double? AverageHeartRate { get; set; }
    public double? MaxHeartRate { get; set; }
    public double? AverageCadence { get; set; }
    public double? TotalWorkKj { get; set; }
    public double? TrainingStressScore { get; set; }
    public double? IntensityFactor { get; set; }
    public string? RawPayload { get; set; }

    [MaxLength(32)]
    public string SyncStatus { get; set; } = "pending";

    public string? SyncError { get; set; }

    [MaxLength(128)]
    public string? GarminActivityId { get; set; }

    public DateTime? SyncedAt { get; set; }
    public DateTime DiscoveredAt { get; set; } = DateTime.UtcNow;
    public DateTime UpdatedAt { get; set; } = DateTime.UtcNow;

    public bool IsSynced => SyncStatus == "synced";
}