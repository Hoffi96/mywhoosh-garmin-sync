FROM mcr.microsoft.com/dotnet/sdk:8.0 AS build
WORKDIR /src
COPY src/MyWhooshGarminSync/*.csproj ./src/MyWhooshGarminSync/
RUN dotnet restore src/MyWhooshGarminSync/MyWhooshGarminSync.csproj
COPY src/MyWhooshGarminSync ./src/MyWhooshGarminSync
RUN dotnet publish src/MyWhooshGarminSync/MyWhooshGarminSync.csproj -c Release -o /app/publish

FROM mcr.microsoft.com/dotnet/aspnet:8.0 AS final
WORKDIR /app
COPY --from=build /app/publish .
ENV ASPNETCORE_URLS=http://+:8000
EXPOSE 8000
ENTRYPOINT ["dotnet", "MyWhooshGarminSync.dll"]