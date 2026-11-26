using Microsoft.EntityFrameworkCore;
using MyWhooshGarminSync.Entities;

namespace MyWhooshGarminSync.Data;

public class AppDbContext(DbContextOptions<AppDbContext> options) : DbContext(options)
{
    public DbSet<Activity> Activities => Set<Activity>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<Activity>(entity =>
        {
            entity.HasIndex(x => x.MyWhooshId).IsUnique();
            entity.HasIndex(x => x.SyncStatus);
        });
    }
}