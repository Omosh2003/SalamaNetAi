from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from .services import create_trial_for_user


User = get_user_model()


@receiver(post_save, sender=User)
def create_new_user_trial(sender, instance, created, **kwargs):
    """
    Automatically create a trial when an ordinary user registers.
    """

    if created:
        create_trial_for_user(instance)
