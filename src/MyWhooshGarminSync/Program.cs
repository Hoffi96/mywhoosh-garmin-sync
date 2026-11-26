using Microsoft.EntityFrameworkCore;
using MyWhooshGarminSync.Configuration;
using MyWhooshGarminSync.Data;
using MyWhooshGarminSync.Services;
using MyWhooshGarminSync.Workers;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddDbContext<AppDbContext>(options =>
    options.UseSqlite(builder.Configuration.GetConnectionString("Sqlite")));

builder.Services.Configure<AppSettings>(builder.Configuration.GetSection(AppSettings.SectionName));
builder.Services.Configure<GarminSettings>(builder.Configuration.GetSection("Garmin"));
builder.Services.Configure<FitFixSettings>(builder.Configuration.GetSection("FitFix"));
builder.Services.Configure<SyncSettings>(builder.Configuration.GetSection("Sync"));

builder.Services.AddHttpClient<MyWhooshClient>();
builder.Services.AddHttpClient<GarminConnectClient>();
builder.Services.AddScoped<FitService>();
builder.Services.AddScoped<SyncService>();
builder.Services.AddHostedService<SyncWorker>();

var app = builder.Build();

using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
    db.Database.EnsureCreated();
}

app.MapGet("/health", () => Results.Ok(new { status = "ok" }));

app.MapGet("/", async (AppDbContext db) =>
{
    var activities = await db.Activities
        .OrderByDescending(x => x.StartTime)
        .ThenByDescending(x => x.Id)
        .ToListAsync();

    var rows = string.Join("", activities.Select(activity => $"""
        <tr>
          <td>{System.Net.WebUtility.HtmlEncode(activity.Name)}</td>
          <td>{activity.StartTime?.ToString("yyyy-MM-dd HH:mm") ?? "-"}</td>
          <td>{activity.SyncStatus}</td>
          <td>{System.Net.WebUtility.HtmlEncode(activity.SyncError ?? "")}</td>
        </tr>
        """));

    return Results.Content($"""
        <!doctype html>
        <html><head><meta charset="utf-8"><title>MyWhoosh Garmin Sync</title></head>
        <body><h1>MyWhoosh Garmin Sync</h1>
        <table border="1"><tr><th>Name</th><th>Start</th><th>Status</th><th>Fehler</th></tr>{rows}</table>
        </body></html>
        """, "text/html");
});

app.MapPost("/refresh", async (SyncService syncService, CancellationToken cancellationToken) =>
{
    try
    {
        var (created, updated) = await syncService.RefreshActivitiesAsync(cancellationToken: cancellationToken);
        return Results.Ok(new { status = "ok", created, updated });
    }
    catch (Exception exception)
    {
        return Results.Json(new { status = "error", detail = exception.Message }, statusCode: 502);
    }
});

app.MapPost("/sync/{activityId:int}", async (int activityId, SyncService syncService, CancellationToken cancellationToken) =>
{
    try
    {
        var activity = await syncService.SyncActivityAsync(activityId, cancellationToken);
        return Results.Ok(new { status = "ok", activityId = activity.Id, syncStatus = activity.SyncStatus, error = activity.SyncError });
    }
    catch (KeyNotFoundException exception)
    {
        return Results.Json(new { status = "error", detail = exception.Message }, statusCode: 404);
    }
    catch (Exception exception)
    {
        return Results.Json(new { status = "error", detail = exception.Message }, statusCode: 502);
    }
});

app.MapPost("/sync-all", async (SyncService syncService, CancellationToken cancellationToken) =>
{
    try
    {
        var results = await syncService.SyncPendingAsync(cancellationToken: cancellationToken);
        return Results.Ok(new
        {
            status = "ok",
            processed = results.Count,
            synced = results.Count(x => x.SyncStatus == "synced"),
            failed = results.Count(x => x.SyncStatus == "failed")
        });
    }
    catch (Exception exception)
    {
        return Results.Json(new { status = "error", detail = exception.Message }, statusCode: 502);
    }
});

app.Run();