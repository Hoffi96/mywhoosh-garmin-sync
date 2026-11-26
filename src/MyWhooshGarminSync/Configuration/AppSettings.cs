namespace MyWhooshGarminSync.Configuration;

public class AppSettings
{
    public const string SectionName = "MyWhoosh";

    public string ApiBase { get; set; } = "https://api.mywhoosh.com";
    public string LoginPath { get; set; } = "/api/user/login";
    public string ActivitiesPath { get; set; } = "/api/activity/list";
    public string ActivityDownloadPath { get; set; } = "/api/activity/download/{activityId}";
    public string Email { get; set; } = string.Empty;
    public string Password { get; set; } = string.Empty;
}

public class GarminSettings
{
    public string Email { get; set; } = string.Empty;
    public string Password { get; set; } = string.Empty;
    public string TokenDirectory { get; set; } = "/data/garmin-tokens";
    public string UploadUrl { get; set; } = "https://connectapi.garmin.com/upload-service/upload";
}

public class FitFixSettings
{
    public bool Enabled { get; set; }
}

public class SyncSettings
{
    public int IntervalMinutes { get; set; } = 15;
    public int ActivityLimit { get; set; } = 100;
}