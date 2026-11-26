using System.Net.Http.Headers;
using System.Text.Json;
using Microsoft.Extensions.Options;
using MyWhooshGarminSync.Configuration;

namespace MyWhooshGarminSync.Services;

public class GarminException(string message) : Exception(message);

public class GarminConnectClient(HttpClient httpClient, IOptions<GarminSettings> options, ILogger<GarminConnectClient> logger)
{
    private readonly GarminSettings _settings = options.Value;

    public async Task<string?> UploadFitAsync(byte[] fitBytes, string filename, CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(_settings.Email) || string.IsNullOrWhiteSpace(_settings.Password))
            throw new GarminException("GARMIN_EMAIL oder GARMIN_PASSWORD fehlt.");

        using var content = new MultipartFormDataContent();
        var fileContent = new ByteArrayContent(fitBytes);
        fileContent.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
        content.Add(fileContent, "file", filename);

        var response = await httpClient.PostAsync(_settings.UploadUrl, content, cancellationToken);
        var body = await response.Content.ReadAsStringAsync(cancellationToken);

        if (!response.IsSuccessStatusCode)
            throw new GarminException($"Garmin-Upload fehlgeschlagen: HTTP {(int)response.StatusCode}: {body}");

        logger.LogInformation("Garmin-Upload-Ergebnis: {Body}", body);

        try
        {
            using var document = JsonDocument.Parse(body);
            var activityId = FindActivityId(document.RootElement);
            return activityId?.ToString();
        }
        catch (JsonException)
        {
            return null;
        }
    }

    private static JsonElement? FindActivityId(JsonElement element)
    {
        if (element.ValueKind != JsonValueKind.Object)
            return null;

        foreach (var name in new[] { "activityId", "activity_id" })
        {
            if (element.TryGetProperty(name, out var value) && value.ValueKind != JsonValueKind.Null)
                return value;
        }

        if (element.TryGetProperty("detailedImportResult", out var detailed))
            return FindActivityId(detailed);

        return null;
    }
}