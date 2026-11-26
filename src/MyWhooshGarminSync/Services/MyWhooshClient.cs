using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.Extensions.Options;
using MyWhooshGarminSync.Configuration;
using MyWhooshGarminSync.Entities;

namespace MyWhooshGarminSync.Services;

public class MyWhooshException(string message) : Exception(message);

public class MyWhooshClient(HttpClient httpClient, IOptions<AppSettings> options, ILogger<MyWhooshClient> logger)
{
    private readonly AppSettings _settings = options.Value;
    private string? _token;

    public async Task LoginAsync(CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(_settings.Email) || string.IsNullOrWhiteSpace(_settings.Password))
            throw new MyWhooshException("MYWHOOSH_EMAIL oder MYWHOOSH_PASSWORD fehlt.");

        var response = await httpClient.PostAsJsonAsync(
            _settings.LoginPath,
            new { email = _settings.Email, password = _settings.Password },
            cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            throw new MyWhooshException($"MyWhoosh-Login fehlgeschlagen: HTTP {(int)response.StatusCode}: {Truncate(body)}");
        }

        using var document = await JsonDocument.ParseAsync(await response.Content.ReadAsStreamAsync(cancellationToken), cancellationToken: cancellationToken);
        var token = FindToken(document.RootElement);

        if (string.IsNullOrWhiteSpace(token))
            throw new MyWhooshException("Kein MyWhoosh-Token gefunden. Bitte MYWHOOSH_LOGIN_PATH bzw. API-Antwort prüfen.");

        _token = token;
        httpClient.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        logger.LogInformation("MyWhoosh-Login erfolgreich.");
    }

    public async Task<List<JsonElement>> GetActivitiesAsync(int limit = 100, CancellationToken cancellationToken = default)
    {
        if (_token is null)
            await LoginAsync(cancellationToken);

        var response = await httpClient.GetAsync($"{_settings.ActivitiesPath}?pageSize={limit}&page=1", cancellationToken);

        if (response.StatusCode == System.Net.HttpStatusCode.Unauthorized)
        {
            await LoginAsync(cancellationToken);
            response = await httpClient.GetAsync($"{_settings.ActivitiesPath}?pageSize={limit}&page=1", cancellationToken);
        }

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            throw new MyWhooshException($"MyWhoosh-Aktivitäten konnten nicht geladen werden: HTTP {(int)response.StatusCode}: {Truncate(body)}");
        }

        using var document = await JsonDocument.ParseAsync(await response.Content.ReadAsStreamAsync(cancellationToken), cancellationToken: cancellationToken);
        var activities = FindActivityList(document.RootElement);

        if (activities.ValueKind != JsonValueKind.Array)
            throw new MyWhooshException("MyWhoosh-Aktivitätsliste konnte nicht interpretiert werden.");

        return activities.EnumerateArray().ToList();
    }

    public async Task<byte[]> DownloadFitAsync(string activityId, CancellationToken cancellationToken = default)
    {
        if (_token is null)
            await LoginAsync(cancellationToken);

        var path = _settings.ActivityDownloadPath.Replace("{activityId}", Uri.EscapeDataString(activityId));
        var response = await httpClient.GetAsync(path, cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            throw new MyWhooshException($"FIT-Download fehlgeschlagen für {activityId}: HTTP {(int)response.StatusCode}: {Truncate(body)}");
        }

        return await response.Content.ReadAsByteArrayAsync(cancellationToken);
    }

    public static Activity ParseActivity(JsonElement raw)
    {
        var activityId = FirstString(raw, "id", "activityId", "activity_id", "rideId");
        if (string.IsNullOrWhiteSpace(activityId))
            throw new ArgumentException("MyWhoosh-Aktivität ohne ID.");

        var startRaw = FirstValue(raw, "startTime", "start_time", "startTimeMillis", "createdTime", "createdAt");
        DateTime? startTime = null;

        if (startRaw.ValueKind == JsonValueKind.Number)
        {
            var timestamp = startRaw.GetDouble();
            var seconds = timestamp > 1e11 ? timestamp / 1000 : timestamp;
            startTime = DateTimeOffset.FromUnixTimeSeconds((long)seconds).UtcDateTime;
        }
        else if (startRaw.ValueKind == JsonValueKind.String && DateTime.TryParse(startRaw.GetString(), null, System.Globalization.DateTimeStyles.RoundtripKind, out var parsed))
        {
            startTime = parsed.ToUniversalTime();
        }

        return new Activity
        {
            MyWhooshId = activityId,
            Name = FirstString(raw, "name", "title", "activityName") ?? "MyWhoosh Activity",
            StartTime = startTime,
            DurationSeconds = (int?)FirstNumber(raw, "duration", "durationSeconds", "ridingTime"),
            DistanceMeters = FirstNumber(raw, "distance", "distanceMeters"),
            AveragePowerWatts = FirstNumber(raw, "avgPower", "averagePower", "avgWatts"),
            MaxPowerWatts = FirstNumber(raw, "maxPower", "maxWatts"),
            AverageHeartRate = FirstNumber(raw, "avgHr", "averageHeartRate", "avgHeartRate"),
            MaxHeartRate = FirstNumber(raw, "maxHr", "maxHeartRate"),
            AverageCadence = FirstNumber(raw, "avgCadence", "averageCadence"),
            TotalWorkKj = FirstNumber(raw, "work", "totalWork", "kj"),
            TrainingStressScore = FirstNumber(raw, "tss", "trainingStressScore"),
            IntensityFactor = FirstNumber(raw, "if", "intensityFactor"),
            RawPayload = raw.GetRawText()
        };
    }

    private static string? FindToken(JsonElement element)
    {
        if (element.ValueKind != JsonValueKind.Object)
            return null;

        foreach (var name in new[] { "token", "accessToken", "access_token" })
        {
            if (element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String)
                return value.GetString();
        }

        if (element.TryGetProperty("data", out var data))
        {
            var nested = FindToken(data);
            if (nested is not null)
                return nested;
        }

        return null;
    }

    private static JsonElement FindActivityList(JsonElement element)
    {
        if (element.ValueKind == JsonValueKind.Object && element.TryGetProperty("data", out var data))
        {
            foreach (var name in new[] { "list", "records" })
            {
                if (data.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.Array)
                    return value;
            }

            if (data.ValueKind == JsonValueKind.Array)
                return data;
        }

        foreach (var name in new[] { "list", "records" })
        {
            if (element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.Array)
                return value;
        }

        return default;
    }

    private static string? FirstString(JsonElement element, params string[] names)
    {
        foreach (var name in names)
        {
            if (element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String)
                return value.GetString();
        }

        return null;
    }

    private static double? FirstNumber(JsonElement element, params string[] names)
    {
        foreach (var name in names)
        {
            if (!element.TryGetProperty(name, out var value))
                continue;

            if (value.ValueKind == JsonValueKind.Number)
                return value.GetDouble();

            if (value.ValueKind == JsonValueKind.String && double.TryParse(value.GetString(), out var parsed))
                return parsed;
        }

        return null;
    }

    private static JsonElement FirstValue(JsonElement element, params string[] names)
    {
        foreach (var name in names)
        {
            if (element.TryGetProperty(name, out var value) && value.ValueKind != JsonValueKind.Null)
                return value;
        }

        return default;
    }

    private static string Truncate(string value) => value.Length <= 500 ? value : value[..500];
}